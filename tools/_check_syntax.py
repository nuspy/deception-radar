import ast, sys
files = sys.argv[1:]
ok = True
for f in files:
    try:
        ast.parse(open(f, encoding='utf-8').read())
        print(f, 'OK')
    except SyntaxError as e:
        ok = False
        print(f, 'FAIL', e.lineno, e.msg)
sys.exit(0 if ok else 1)
