# classmethod, staticmethod, property and super, printing only text.

class Base:
    label = "base"

    def __init__(self):
        self._name = "unset"

    @classmethod
    def make(cls):
        return cls()

    @classmethod
    def which(cls):
        return cls.label

    @staticmethod
    def plain(word):
        return word

    @property
    def name(self):
        """The name."""
        return self._name

    @name.setter
    def name(self, value):
        self._name = value

    @name.deleter
    def name(self):
        self._name = "deleted"

    @property
    def fixed(self):
        return "fixed"

    def describe(self):
        return "base"


class Child(Base):
    label = "child"

    def describe(self):
        print("child describe")
        return super().describe()

    @classmethod
    def which(cls):
        print("child which")
        return super().which()

    def explicit(self):
        return super(Child, self).describe()


def no_self(word):
    return word


c = Child.make()
print(type(c).__name__)
print(Child.which())
print(c.which())
print(Base.which())
print(Child.plain("static"), c.plain("static"))
print(c.name)
c.name = "set"
print(c.name)
del c.name
print(c.name)
print(Base.name.__doc__)
print(c.describe())
print(c.explicit())

try:
    c.fixed = "x"
except AttributeError:
    print("no setter")
try:
    del c.fixed
except AttributeError:
    print("no deleter")

print(type(super(Child, c)).__name__)
print(super(Child, c).__self_class__.__name__)
print(super(Child, c).__thisclass__.__name__)
sm = staticmethod(no_self)
print(type(sm).__name__, sm.__func__.__name__, sm("called"))
cm = classmethod(no_self)
print(type(cm).__name__, cm.__wrapped__.__name__, cm.__name__)

try:
    super(Child, "not a child")
except TypeError as e:
    print(e)


def no_args():
    return super()

try:
    no_args()
except RuntimeError as e:
    print(e)
