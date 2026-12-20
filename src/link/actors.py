from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

import link.models as models


@dataclass(frozen=True, slots=True)
class Admin:
    pass


@dataclass(frozen=True, slots=True)
class Token:
    token: models.Token


type Kind = Admin | Token
