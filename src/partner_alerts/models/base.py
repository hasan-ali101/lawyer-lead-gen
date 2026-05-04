from sqlalchemy.orm import DeclarativeBase


# All models use this base. Sqlalchemy uses its metadata 
# registry to track which tables exist 
class Base(DeclarativeBase):
    pass