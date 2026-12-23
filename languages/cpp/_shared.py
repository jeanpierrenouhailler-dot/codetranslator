"""Values shared by the C++ source front end."""

from languages.c.types import CType

AUTO = CType("auto")  # the type of a variable declared auto, until its initializer gives it
