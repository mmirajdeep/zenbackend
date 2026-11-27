from typing import Literal

import phonenumbers
from pydantic import BaseModel, Field, ValidationInfo, field_validator


class Person(BaseModel):
    name: str = Field(min_length=1, max_length=100, pattern=r"^[^\x00-\x1f\x7f]+$")
    # A plain email address: letters, digits and . _ % + - before the @, a normal domain after it.
    email: str = Field(
        max_length=254,
        pattern=r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}$",
    )
    phone_code: str = Field(
        default="+977", pattern=r"^\+\d{1,4}$"
    )  # country calling code, e.g. +977
    # Optional; the number without the country code. Digits, spaces and ( ) . - only.
    phone: str = Field(default="", max_length=25, pattern=r"^[0-9 ().-]*$")
    website: str = Field(default="", max_length=200)

    # A phone number is optional. When given, it must be a possible number for the chosen country,
    # and is stored in the standard international form, e.g. "+977 984-1234567".
    @field_validator("phone")
    @classmethod
    def check_phone(cls, value: str, info: ValidationInfo) -> str:
        if not value.strip():
            return ""
        try:
            number = phonenumbers.parse(info.data.get("phone_code", "") + value)
        except phonenumbers.NumberParseException:
            raise ValueError("not a phone number")
        if not phonenumbers.is_possible_number(number):
            raise ValueError("not a possible phone number for this country")
        return phonenumbers.format_number(
            number, phonenumbers.PhoneNumberFormat.INTERNATIONAL
        )


class Enquiry(Person):
    company: str = Field(default="", max_length=150, pattern=r"^[^\x00-\x1f\x7f]*$")
    service: str = Field(default="", max_length=100, pattern=r"^[^\x00-\x1f\x7f]*$")
    message: str = Field(
        min_length=1, max_length=5000, pattern=r"^[^\x00-\x08\x0b\x0c\x0e-\x1f\x7f]+$"
    )


# A job applicant: the phone number is required.
class Applicant(Person):
    phone: str = Field(min_length=3, max_length=25, pattern=r"^[0-9 ().-]*$")
    code: str = Field(pattern=r"^\d{6}$")  # the code emailed to the applicant


class CodeRequest(BaseModel):
    email: str = Field(
        max_length=254,
        pattern=r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}$",
    )


class JobIn(BaseModel):
    title: str = Field(min_length=1, max_length=150, pattern=r"^[^\x00-\x1f\x7f]+$")
    location: str = Field(default="", max_length=100, pattern=r"^[^\x00-\x1f\x7f]*$")
    type: Literal["Full-time", "Part-time", "Contract", "Internship"] = "Full-time"
    description: str = Field(min_length=1, max_length=10000)
    open: bool = True


class ApplicationPatch(BaseModel):
    done: bool


class Login(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=200)


class Forgot(BaseModel):
    email: str = Field(max_length=254)


class Reset(BaseModel):
    token: str = Field(max_length=2000)
    password: str = Field(min_length=10, max_length=200)


class ContactResponse(BaseModel):
    ok: bool = True
    message: str = (
        "Thank you. We have your request and will reply within one working day."
    )


class TokenResponse(BaseModel):
    token: str


class HealthResponse(BaseModel):
    ok: bool = True
    email_configured: bool
