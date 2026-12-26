import unicodedata
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


def has_control_characters(value: str) -> bool:
    return any(unicodedata.category(character) == 'Cc' for character in value)


class UserBase(BaseModel):
    username: str = Field(min_length=3, max_length=25)
    email: EmailStr = Field(max_length=120)

    @field_validator('username')
    @classmethod
    def validate_username(cls, value: str) -> str:
        if has_control_characters(value):
            raise ValueError('Username must not contain control characters.')

        if any(character.isspace() for character in value):
            raise ValueError(
                'Username must not contain whitespace.'
            )

        return value


class UserCreate(UserBase): 
    password: str = Field(min_length=8, max_length=64)
    birth_date: date

    @field_validator('password')
    @classmethod
    def validate_password(cls, value: str) -> str:
        if has_control_characters(value):
            raise ValueError('Password must not contain control characters.')

        if any(character.isspace() for character in value):
            raise ValueError('Password must not contain whitespace.')

        return value

class UserUpdate(UserBase):
    username: str | None = Field(min_length=3, max_length=25, default=None)
    email: EmailStr | None = Field(max_length=120, default=None)
    birth_date: date | None = Field(default=None)

class UserPublic(BaseModel):
    model_config= ConfigDict(from_attributes=True)
 
    id: int
    username: str
        
class UserPrivate(UserPublic):
    email: EmailStr
    birth_date: date


class TodoBase(BaseModel):
    title: str = Field(min_length=3, max_length=50)
    description: str = Field(min_length=1, max_length=200)
    completed: bool = Field(default= False)
    priority: int = Field(gt=0, lt=6)

class TodoCreate(TodoBase):
    pass

class TodoResponse(TodoBase):
    model_config= ConfigDict(from_attributes=True)
    
    id: int
    date_deployed: datetime
    user_id: int
    author: UserPublic

class TodoUpdate(BaseModel):
    title: str | None = Field(min_length=3, max_length=50, default=None)
    description: str | None = Field(min_length=1, max_length=200, default=None)
    completed: bool | None = Field(default=None)
    priority: int | None = Field(gt=0, lt=6, default=None)

class PaginatedTodosResponse(BaseModel):
    todos: list[TodoResponse]
    total: int 
    limit: int 
    skip: int
    sort: Literal["date", "priority", "state"]
    order: Literal["asc", "desc"]
    has_more: bool

class Token(BaseModel):
    access_token: str
    token_type: str


class LoginCredentials(BaseModel):
    username: str
    password: str

    @field_validator('password')
    @classmethod
    def validate_password(cls, value: str) -> str:
        if has_control_characters(value):
            raise ValueError('Password must not contain control characters.')

        if any(character.isspace() for character in value):
            raise ValueError('Password must not contain whitespace.')

        return value


class ForgotPasswordRequest(BaseModel):
    email: EmailStr = Field(max_length=120)


class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str = Field(min_length=8, max_length=64)

    @field_validator('new_password')
    @classmethod
    def validate_password(cls, value: str) -> str:
        if has_control_characters(value):
            raise ValueError('Password must not contain control characters.')

        if any(character.isspace() for character in value):
            raise ValueError('Password must not contain whitespace.')

        return value



class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=64)

    @field_validator('new_password')
    @classmethod
    def validate_password(cls, value: str) -> str:
        if has_control_characters(value):
            raise ValueError('Password must not contain control characters.')

        if any(character.isspace() for character in value):
            raise ValueError('Password must not contain whitespace.')

        return value