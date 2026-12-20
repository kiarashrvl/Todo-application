from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class UserBase(BaseModel):
    username: str = Field(min_length=3, max_length=25)
    email: EmailStr = Field(max_length=120)
    role: str = Field(default= 'user')

class UserCreate(UserBase): 
    password: str = Field(min_length=8)
    birth_date: date

class UserUpdate(UserBase):
    username: str | None = Field(min_length=3, max_length=25, default=None)
    email: EmailStr | None = Field(max_length=120, default=None)
    birth_date: date | None = Field(default=None)
    role: str | None = Field(default=None)

class UserPublic(BaseModel):
    model_config= ConfigDict(from_attributes=True)

    id: int
    username: str
    role: str
        
class UserPrivate(UserPublic):
    email: EmailStr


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

