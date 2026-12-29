"""Test bazasi daraxtining javob sxemalari.

Daraxt ikki bosqichda beriladi: avval fanlar ro'yxati, keyin bitta fanning
butun ichki daraxti. Ikkinchi so'rov boblarning testlarini ham olib keladi,
shuning uchun bobni ochish uchun yana so'rov yubormaydi -- eng katta fan
88 ta test, ya'ni javob kichik.
"""

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

SectionKind = Literal["chapters", "tests"]


class CatalogSubjectSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    subject: str = Field(..., description="Fan nomi")
    test_count: int = Field(0, description="Shu fandagi testlar soni")
    question_count: int = Field(0, description="Shu fandagi savollar soni")


class CatalogTestSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int = Field(..., description="Test id -- sessiya shu bilan boshlanadi")
    title: str = Field(..., description="Ro'yxatda ko'rinadigan nom")
    question_count: int = Field(0, description="Savollar soni")
    test_no: Optional[int] = Field(None, description="Bob ichidagi tartib raqami")


class CatalogChapterSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    key: str = Field(..., description="Manzil uchun barqaror belgi")
    name: str = Field(..., description="Bob nomi")
    no: Optional[int] = Field(None, description="Bob raqami")
    subtitle: Optional[str] = Field(
        None, description="Ostki qator -- faqat bob nomi yetarli bo'lmaganda",
    )
    test_count: int = Field(0, description="Bobdagi testlar soni")
    question_count: int = Field(0, description="Bobdagi savollar soni")
    tests: list[CatalogTestSchema] = Field(default_factory=list)


class CatalogSectionSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    key: str = Field(..., description="Manzil uchun barqaror belgi")
    title: str = Field(..., description="To'plam nomi")
    kind: SectionKind = Field(
        ...,
        description="`chapters` -- ichida boblar bor, `tests` -- testlar to'g'ridan-to'g'ri",
    )
    test_count: int = Field(0, description="Bo'limdagi testlar soni")
    chapter_count: int = Field(0, description="Bo'limdagi boblar soni")
    chapters: list[CatalogChapterSchema] = Field(default_factory=list)
    tests: list[CatalogTestSchema] = Field(default_factory=list)


class CatalogSubjectTreeSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    subject: str = Field(..., description="Fan nomi")
    test_count: int = Field(0, description="Fandagi testlar soni")
    sections: list[CatalogSectionSchema] = Field(default_factory=list)
