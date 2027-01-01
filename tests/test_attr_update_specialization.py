# Warm both attribute sites before changing their assumptions.
class Box:
    def __init__(self):
        self.value = 1

    def add(self, delta):
        self.value += delta

    def scale(self):
        self.value *= 2


box = Box()
for _ in range(20):
    box.add(1)
    box.scale()
print(box.value)

box.__dict__ = {"padding": -1, "value": 5}
box.add(4)
print(box.value, box.padding)
box.add(2**90)
print(box.value)


class Delta:
    def __radd__(self, left):
        box.__dict__ = {"other": 8}
        return left - 1


box.add(Delta())
print(box.value, box.other)


class Field:
    def __get__(self, obj, cls):
        return 10

    def __set__(self, obj, value):
        print("assigned", value)


Box.value = Field()
box.add(3)
box.scale()
print(box.__dict__["value"])


class Temporary:
    def __init__(self):
        self.n = 2

    def __del__(self):
        print("finalized", self.n)


for _ in range(3):
    Temporary().n += 1
