[
 ("commakey-on", ["action|launch", "delay|1500", "clear"], 500),
 ("commas-on", ["clear", "prgm", "down", "enter", "enter"], 1500),
 ("typed", ["clear"] + list("1234567") + ["+"] + list("8000"), 300),
 ("enter", ["enter"], 1000),
 ("decimal", list("98765.4321") + ["enter"], 1000),
 ("negative", ["(-)"] + list("5000000") + ["*", "2", "enter"], 1000),
 ("small", list("999") + ["enter"], 1000),
 ("list", ["2nd", "(", "1", ",", "2", "3", "4", "5", "2nd", ")", "enter"], 1000),
]
