from pydantic import BaseModel


class HomeCategoryDTO(BaseModel):
    id: str
    title: str
    icon: str
