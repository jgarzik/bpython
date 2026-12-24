# Frame attributes reached through a traceback, printing only text.

def fail(arg):
    local = "value"
    raise ValueError("boom")


def catch():
    try:
        fail("argument")
    except ValueError as e:
        return e.__traceback__


tb = catch()
outer = tb.tb_frame
inner = tb.tb_next.tb_frame
print(outer.f_code.co_name, inner.f_code.co_name)
print("outer line ok" if tb.tb_lineno == 10 else "outer line wrong")
print("inner line ok" if tb.tb_next.tb_lineno == 5 else "inner line wrong")
print("f_lineno ok" if inner.f_lineno == 5 else "f_lineno wrong")
print("back ok" if inner.f_back is outer else "back wrong")
print("globals ok" if inner.f_globals is outer.f_globals else "globals wrong")
print("module back ok" if outer.f_back.f_code.co_name == "<module>"
      else "module back wrong")
print("lasti ok" if inner.f_lasti >= 0 else "lasti wrong")
print(inner.f_trace)
print(inner.f_locals["arg"], inner.f_locals["local"])
print("builtins ok" if inner.f_builtins["len"] is len else "builtins wrong")
inner.clear()
print(type(inner).__name__)
