/*
 * COMMAKEY - live thousands separators on the TI-84 Plus CE home screen.
 *
 * Run once to turn on, run again to turn off.
 *
 * Two hooks are installed through capnhook (they are copied into capnhook's
 * storage, so they keep working after this program exits):
 *   - a raw key hook that keeps separator tokens in the right places in the
 *     line you are typing, and strips them right before ENTER evaluates it;
 *   - a token hook that makes the separator token display as ",".
 */
#include <capnhook.h>
#include <ti/screen.h>
#include <ti/getcsc.h>

/* Hook code lives in hook.s; these symbols mark the start/end of each hook. */
extern hook_t key_hook;
extern char key_hook_end[];
extern hook_t token_hook;
extern char token_hook_end[];

/* IDs are 24-bit and must be unique across capnhook users. */
#define KEY_HOOK_ID   0x0C4D01
#define TOKEN_HOOK_ID 0x0C4D02

static void say(const char *line1, const char *line2)
{
    os_ClrHome();
    os_PutStrFull(line1);
    os_NewLine();
    if (line2) os_PutStrFull(line2);
    os_NewLine();
    os_PutStrFull("Press any key.");
    while (!os_GetCSC());
}

int main(void)
{
    bool installed = false;
    hook_error_t err;

    err = hook_IsInstalled(KEY_HOOK_ID, &installed);
    if (err != HOOK_SUCCESS && err != HOOK_ERROR_NO_MATCHING_ID) {
        say("COMMAKEY: hook database", "error. Is CAPNHOOK installed?");
        return 1;
    }

    if (installed) {
        hook_Uninstall(KEY_HOOK_ID);
        hook_Uninstall(TOKEN_HOOK_ID);
        err = hook_Sync();
        say("Live commas: OFF", err ? "(sync error)" : "Run again to turn on.");
        return 0;
    }

    err = hook_Install(KEY_HOOK_ID, &key_hook,
                       (size_t)(key_hook_end - (char *)&key_hook),
                       HOOK_TYPE_RAW_KEY, 10, "COMMAKEY: live thousands separators");
    if (!err)
        err = hook_Install(TOKEN_HOOK_ID, &token_hook,
                           (size_t)(token_hook_end - (char *)&token_hook),
                           HOOK_TYPE_TOKEN, 10, "COMMAKEY: show separator as comma");
    if (!err)
        err = hook_Sync();
    else
        hook_Discard();

    if (err == HOOK_ERROR_NEEDS_GC) {
        say("Archive needs a garbage", "collect. Do it, then rerun.");
        return 1;
    }
    if (err) {
        char buf[] = "Install failed (error 0)";
        buf[22] = (char)('0' + (err % 10));
        say(buf, NULL);
        return 1;
    }
    say("Live commas: ON", "Run again to turn off.");
    return 0;
}
