; COMMAKEY hooks - live thousands separators on the TI-84 Plus CE home screen.
;
; Separator token: ";" (BB D6). It is never valid in an expression, so it can
; only ever be one of ours. The token hook makes it *display* as ",", and the
; key hook strips every one of them right before ENTER evaluates the line.
;
; Both hooks are copied by capnhook into its own storage, so they must be
; position-independent. The key hook is a tiny PIC stub: for the keys we care
; about it copies the main body into cursorImage (1020 bytes of RAM that TI-OS
; documents as safe) and runs it there, so the body can use absolute calls.
;
; capnhook conventions: on entry IX = hook address + 1. Setting bit 0 of
; (iy-10) means "not handled": capnhook restores the registers and the OS
; processes the key normally. Resetting it returns our registers to the OS.

	.assume	adl=1

; ---- TI-OS equates (from the CE toolchain's ti84pce.inc) ----
cxCurApp	= 0xD007E0
menuCurrent	= 0xD00824
editTop		= 0xD02437
editCursor	= 0xD0243A
editTail	= 0xD0243D
editBtm		= 0xD02440
cursorImage	= 0xE30800
curRow		= 0xD00595
curUnder	= 0xD00599
curCol		= 0xD00596
_BufLeft	= 0x020CF8
_BufRight	= 0x020CFC
_BufInsert	= 0x020D00
_BufDelete	= 0x020D0C
_BufToTop	= 0x020D28
_CursorLeft	= 0x020D48
_CursorRight	= 0x020D4C
_CursorOff	= 0x0208A8
_CursorOn	= 0x0208B0
_DispEOW	= 0x020D68
cxCmd		= 0x40		; home screen context
kEnter		= 0x05
kDel		= 0x0A
kDecPnt		= 0x8D
k0		= 0x8E
k9		= 0x97
flag_continue	= 10		; bit 0 of (iy-10), capnhook
textFlags	= 5		; (iy+5) bit 4: insert mode
textInsMode	= 4
mathprintFlags	= 0x44		; (iy+0x44) bit 5: MathPrint on
mathprintEnabled = 5
cmdFlags	= 0x0C		; (iy+0x0C) bit 5: nothing typed yet on this line
cmdVirgin	= 5
SEP_TOKEN	= 0xBBD6	; ";"

; ---- working variables (end of cursorImage, after the copied body) ----
RUN	= cursorImage
VARS	= cursorImage + 0x3C0
vKey	= VARS + 0
vMP	= VARS + 1	; 1 = MathPrint mode
vL	= VARS + 2	; integer digits left of cursor
vR	= VARS + 3	; integer digits right of cursor
vN	= VARS + 4	; digits in the finished number (0 = no separators)
vI	= VARS + 5	; digit index while rebuilding
vK	= VARS + 6	; tokens moved right in phase 2
vLnew	= VARS + 7	; tokens in rebuilt left part
vS	= VARS + 8	; tokens crossed going left
vTarget	= VARS + 9	; 1 = token at cursor is deleted/replaced by the key
vTCount	= VARS + 10	; 1 = that token / inserted digit counts as a digit
vVirt	= VARS + 11	; 1 = key inserts a digit at the cursor
vRSeps	= VARS + 12	; 1 = digits right of cursor stay in the integer part
vFrac	= VARS + 13	; 1 = we are in a fraction/exponent: no separators
vSRow	= VARS + 14	; Classic: screen row/col of the start of the number
vSCol	= VARS + 15
vTFlags	= VARS + 16	; Classic: saved text flags (insert mode)

	.macro	CALLB target
	call	RUN + (\target - body)
	.endm
	.macro	JPB target
	jp	RUN + (\target - body)
	.endm

	.section .text
	.global	_key_hook
	.global	_key_hook_end
	.global	_token_hook
	.global	_token_hook_end

; =====================================================================
; Raw key hook (A = key code)
; =====================================================================
_key_hook:
	.db	0x83
	set	0, (iy - flag_continue)
	or	a, a
	ret	z
	ld	b, a
	ld	a, (cxCurApp)
	cp	a, cxCmd
	ret	nz
	ld	a, (menuCurrent)
	or	a, a
	ret	nz
	ld	a, b
	cp	a, kEnter
	jr	z, .Lgo
	cp	a, kDel
	jr	z, .Lgo
	cp	a, kDecPnt
	ret	c
	cp	a, k9 + 1
	ret	nc
.Lgo:
	push	bc
	lea	hl, ix + (body - (_key_hook + 1))
	ld	de, RUN
	ld	bc, body_end - body
	ldir
	pop	bc
	jp	RUN

; ---------------------------------------------------------------------
; Body: runs at RUN (cursorImage). B = key.
; ---------------------------------------------------------------------
body:
	ld	a, b
	ld	(vKey), a
	cp	a, kEnter
	jr	nz, .Lnotenter
	JPB	strip_all
.Lnotenter:
	xor	a, a
	ld	hl, VARS + 1		; keep vKey (VARS + 0)
	ld	b, 13
.Lclr:	ld	(hl), a
	inc	hl
	djnz	.Lclr
	bit	mathprintEnabled, (iy + mathprintFlags)
	jr	z, .Lclassic
	ld	a, 1
	ld	(vMP), a
	jr	.Lmodeok
.Lclassic:
	; Classic, nothing typed yet on this line: let the OS start the line.
	bit	cmdVirgin, (iy + cmdFlags)
	jr	nz, .Lskip
	; Classic: only handle typing at the end of the line. Edits in the
	; middle are left to the OS (ENTER still strips every separator).
	CALLB	tail_class
	or	a, a
	jr	z, .Lmodeok
.Lskip:	JPB	done_continue
.Lmodeok:
	; ---- what does this key do to the token at the cursor? ----
	CALLB	tail_class		; 0 end, 1 digit, 2 sep, 3 point/E, 4 other
	ld	c, a
	ld	a, (vKey)
	cp	a, kDel
	jr	nz, .Lnotdel
	ld	a, c			; DEL: only matters on a digit or separator
	cp	a, 1
	jr	z, .Ldel
	cp	a, 2
	jr	z, .Ldel
	JPB	done_continue
.Ldel:	ld	a, 1
	ld	(vTarget), a		; delete it, it does not count
	ld	(vRSeps), a
	jr	.Lmode_set
.Lnotdel:
	; digit or point. Overwrite mode on a digit/separator = replace it.
	ld	e, 0
	bit	textInsMode, (iy + textFlags)
	jr	nz, .Lins
	ld	a, c
	cp	a, 1
	jr	z, .Lrep
	cp	a, 2
	jr	nz, .Lins
.Lrep:	ld	e, 1
	ld	a, 1
	ld	(vTarget), a
.Lins:	ld	a, (vKey)
	cp	a, kDecPnt
	jr	z, .Lmode_set		; point: no count, right side becomes fraction
	ld	a, 1			; digit
	ld	(vRSeps), a
	ld	(vTCount), a
	ld	a, e
	or	a, a
	jr	nz, .Lmode_set
	ld	a, 1
	ld	(vVirt), a
.Lmode_set:

	; ---- count integer digits to the right of the cursor (R) ----
	ld	hl, (editTail)
	ld	c, 0
.Lrcount:
	push	hl
	ld	de, (editBtm)
	or	a, a
	sbc	hl, de
	pop	hl
	jr	nc, .Lrdone
	ld	a, (hl)
	cp	a, 0xBB
	jr	nz, .Lrone
	inc	hl
	ld	a, (hl)
	inc	hl
	cp	a, 0xD6
	jr	z, .Lrcount		; separator: skip
	jr	.Lrdone
.Lrone:	sub	a, 0x30
	cp	a, 10
	jr	nc, .Lrdone
	inc	hl
	inc	c
	ld	a, c
	cp	a, 120
	jr	nc, .Lbail
	jr	.Lrcount
.Lrdone:
	ld	a, c
	ld	(vR), a

	ld	a, (vMP)
	or	a, a
	jr	nz, .Lnocur
	call	_CursorOff
.Lnocur:
	; ---- walk left over the integer run (L digits, S tokens) ----
.Lleft:
	ld	hl, (editCursor)
	ld	de, (editTop)
	or	a, a
	sbc	hl, de
	jr	z, .Lleftdone		; at the start of the line
	CALLB	mv_left
	CALLB	tail_class
	cp	a, 1
	jr	z, .Lldig
	cp	a, 2
	jr	z, .Llsep
	cp	a, 3			; '.' or E before the run: fraction/exponent
	jr	nz, .Llother
	ld	a, 1
	ld	(vFrac), a
.Llother:
	CALLB	mv_right		; step back over the non-digit
	jr	.Lleftdone
.Lldig:	ld	hl, vL
	inc	(hl)
	ld	a, (hl)
	cp	a, 120
	jr	nc, .Lbail_left
.Llsep:	ld	hl, vS
	inc	(hl)
	jr	.Lleft
.Lbail_left:
	ld	hl, vS
	inc	(hl)
	; put the cursor back where it was and give up (very long number)
	JPB	restore_and_continue
.Lbail:
	JPB	done_continue
.Lleftdone:
	ld	a, (curRow)
	ld	(vSRow), a
	ld	a, (curCol)
	ld	(vSCol), a

	; ---- N = digits in the finished integer part ----
	ld	a, (vFrac)
	or	a, a
	jr	nz, .LNset		; fraction: N = 0, no separators anywhere
	ld	a, (vL)
	ld	b, a
	ld	a, (vRSeps)
	or	a, a
	jr	z, .LNb			; point: N = L
	ld	a, (vR)
	add	a, b
	ld	b, a
	ld	a, (vVirt)		; + inserted digit
	add	a, b
	ld	b, a
	ld	a, (vTarget)		; - deleted token (DEL)
	or	a, a
	jr	z, .LNb
	ld	a, (vTCount)
	or	a, a
	jr	nz, .LNb
	ld	a, (vR)			; DEL on a separator with no digit after: nothing
	or	a, a
	jr	z, .LNb
	dec	b
.LNb:	ld	a, b
.LNset:	ld	(vN), a

	; ---- phase 1: rebuild the L digits left of the cursor ----
.Lp1:	ld	a, (vL)
	ld	hl, vI
	cp	a, (hl)
	jr	z, .Lp1done
	CALLB	tail_class
	cp	a, 2
	jr	nz, .Lp1dig
	call	_BufDelete
	jr	.Lp1
.Lp1dig:
	call	_BufRight
	ld	hl, vLnew
	inc	(hl)
	ld	hl, vI
	inc	(hl)
	ld	a, (hl)
	CALLB	need_sep
	jr	nc, .Lp1
	CALLB	ins_sep
	ld	hl, vLnew
	inc	(hl)
	jr	.Lp1
.Lp1done:

	; ---- phase 2: the key's own digit, then the digits to the right ----
	CALLB	drop_seps
	ld	a, (vTarget)
	or	a, a
	jr	z, .Lnotarget
	CALLB	tail_class
	cp	a, 1
	jr	nz, .Lnotarget		; nothing to delete/replace after all
	call	_BufRight		; step over the token the key will act on
	ld	hl, vK
	inc	(hl)
	ld	a, (vTCount)
	or	a, a
	jr	z, .Lp2
	jr	.Lcountone
.Lnotarget:
	ld	a, (vVirt)
	or	a, a
	jr	z, .Lp2
.Lcountone:
	ld	hl, vI
	inc	(hl)
	ld	a, (hl)
	CALLB	need_sep
	jr	nc, .Lp2
	CALLB	ins_sep
	ld	hl, vK
	inc	(hl)
.Lp2:	CALLB	tail_class
	cp	a, 2
	jr	nz, .Lp2notsep
	call	_BufDelete
	jr	.Lp2
.Lp2notsep:
	cp	a, 1
	jr	nz, .Lp2done
	call	_BufRight
	ld	hl, vK
	inc	(hl)
	ld	a, (vRSeps)
	or	a, a
	jr	z, .Lp2
	ld	hl, vI
	inc	(hl)
	ld	a, (hl)
	CALLB	need_sep
	jr	nc, .Lp2
	CALLB	ins_sep
	ld	hl, vK
	inc	(hl)
	jr	.Lp2
.Lp2done:
	; back to the cursor position
	ld	a, (vK)
	CALLB	buf_left_n

	ld	a, (vMP)
	or	a, a
	jr	z, .Lclassic_key
	JPB	done_continue		; MathPrint: the OS does the key and redraws

	; Classic: the screen cursor is at the start of the number (we walked
	; there with CursorLeft). Redraw the number from there, then put the
	; buffer and screen cursors exactly where the key will act, and let the
	; OS handle the key (it redraws from the cursor onward).
.Lclassic_key:
	ld	a, (iy + textFlags)	; DispEOW can clear the insert-mode flag
	ld	(vTFlags), a
	ld	a, (vLnew)
	CALLB	buf_left_n		; buffer back to the start of the number
	call	_DispEOW
	ld	a, (vTFlags)
	ld	(iy + textFlags), a
	ld	a, (vLnew)		; buffer forward to the key's position
	or	a, a
	jr	z, .Lcpos
	ld	b, a
.Lcbr:	push	bc
	call	_BufRight
	pop	bc
	djnz	.Lcbr
.Lcpos:	ld	a, (vSRow)		; screen position = start + Lnew cells
	ld	b, a
	ld	a, (vLnew)
	ld	c, a
	ld	a, (vSCol)
	add	a, c
.Lwrap:	cp	a, 26
	jr	c, .Lwrapped
	sub	a, 26
	inc	b
	jr	.Lwrap
.Lwrapped:
	ld	(curCol), a
	ld	a, b
	ld	(curRow), a
	; the character the cursor blinks over = the token now at the cursor
	CALLB	tail_class
	ld	c, ' '
	or	a, a
	jr	z, .Lcu
	ld	c, ','
	cp	a, 2
	jr	z, .Lcu
	ld	hl, (editTail)		; digit, '.', or other 1-byte token: its char
	ld	c, (hl)
	cp	a, 4
	jr	nz, .Lcu
	ld	c, ' '			; something else: leave the OS's value alone
	ld	a, (curUnder)
	ld	c, a
.Lcu:	ld	a, c
	ld	(curUnder), a
	call	_CursorOn
	JPB	done_continue

; ---------------------------------------------------------------------
; Undo the leftward walk (used when giving up), then let the OS continue.
restore_and_continue:
	ld	a, (vS)
	or	a, a
	jr	z, .Lrc2
	ld	b, a
.Lrc1:	push	bc
	CALLB	mv_right
	pop	bc
	djnz	.Lrc1
.Lrc2:	ld	a, (vMP)
	or	a, a
	jr	nz, done_continue
	call	_CursorOn
done_continue:
	set	0, (iy - flag_continue)
	ret

; ---------------------------------------------------------------------
; ENTER: remove every separator from the line, then let the OS evaluate.
strip_all:
	call	_BufToTop
.Ls:	CALLB	tail_class
	or	a, a
	jr	z, done_continue
	cp	a, 2
	jr	nz, .Lsnext
	call	_BufDelete
	jr	.Ls
.Lsnext:
	call	_BufRight
	jr	.Ls

; ---------------------------------------------------------------------
; A = class of the token right of the cursor:
; 0 end, 1 digit, 2 separator, 3 '.' or E, 4 other
tail_class:
	ld	hl, (editTail)
	ld	de, (editBtm)
	or	a, a
	sbc	hl, de
	jr	nc, .Ltend
	add	hl, de
	ld	a, (hl)
	cp	a, 0xBB
	jr	z, .Lttwo
	cp	a, 0x30
	jr	c, .Ltother
	cp	a, 0x3A
	jr	c, .Ltdig
	cp	a, 0x3C
	jr	c, .Ltpt
.Ltother:
	ld	a, 4
	ret
.Ltdig:	ld	a, 1
	ret
.Ltpt:	ld	a, 3
	ret
.Lttwo:	inc	hl
	ld	a, (hl)
	cp	a, 0xD6
	jr	nz, .Ltother
	ld	a, 2
	ret
.Ltend:	xor	a, a
	ret

; Carry set if a separator belongs after digit A: A < N and (N-A) % 3 == 0
need_sep:
	ld	b, a
	ld	a, (vN)
	sub	a, b
	jr	z, .Lnsno
	jr	c, .Lnsno
.Lnsm:	sub	a, 3
	jr	z, .Lnsyes
	jr	nc, .Lnsm
.Lnsno:	or	a, a
	ret
.Lnsyes:
	scf
	ret

ins_sep:
	ld	de, SEP_TOKEN
	jp	_BufInsert

; delete separators sitting right of the cursor
drop_seps:
	CALLB	tail_class
	cp	a, 2
	ret	nz
	call	_BufDelete
	jr	drop_seps

; move buffer cursor left A tokens (buffer only)
buf_left_n:
	or	a, a
	ret	z
	ld	b, a
.Lbl:	push	bc
	call	_BufLeft
	pop	bc
	djnz	.Lbl
	ret

; one token left/right: Classic moves the screen cursor too
mv_left:
	ld	a, (vMP)
	or	a, a
	jp	nz, _BufLeft
	jp	_CursorLeft
mv_right:
	ld	a, (vMP)
	or	a, a
	jp	nz, _BufRight
	jp	_CursorRight
body_end:
_key_hook_end:

; =====================================================================
; Token hook: show the separator token as "," on the home screen.
; DE = token number * 3; BB D6 is 0x582 + 3*0xD6 = 0x804.
; =====================================================================
_token_hook:
	.db	0x83
	set	0, (iy - flag_continue)
	ld	a, (cxCurApp)
	cp	a, cxCmd
	ret	nz
	ld	hl, 0x804
	or	a, a
	sbc	hl, de
	ret	nz
	lea	hl, ix + (sep_string - (_token_hook + 1))
	res	0, (iy - flag_continue)
	ret
sep_string:
	.db	0, 1, ','
_token_hook_end:
