import ast
source = """
def collect(a, *, b, c=3, d, e=None):
    return {**a, 'b': b, **d, 'c': c, 'e': e}
"""
tree = ast.parse(source)
func = tree.body[0]
print([x is None for x in func.args.kw_defaults])
print([x is None for x in func.body[0].value.keys])
ns = {}
exec(compile(tree, '', 'exec'), ns)
print(ns['collect']({'a': 1}, b=2, d={'b': 4}))
for mutate in ('kw_defaults', 'keys', 'values', 'missing'):
    tree = ast.parse(source)
    func = tree.body[0]
    value = func.body[0].value
    if mutate == 'kw_defaults':
        func.args.kw_defaults.pop()
    elif mutate == 'keys':
        value.keys.pop()
    elif mutate == 'values':
        value.values[1] = None
    else:
        value.keys.pop()
        value.values[1] = None
    try:
        compile(tree, '', 'exec')
    except Exception as exc:
        print(type(exc).__name__, str(exc))

for source in ("x = 1", "del x", "x, y = pair"):
    tree = ast.parse(source)
    tree.body[0].targets[0] = None
    try:
        compile(tree, '', 'exec')
    except Exception as exc:
        print(type(exc).__name__, str(exc))
