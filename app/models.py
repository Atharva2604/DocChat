from  sqlalchemy.orm import DeclarativeBase,mapped_column
from sqlalchemy import Integer, String ,DateTime , ForeignKey

import datetime
import uuid

class Base(DeclarativeBase):
    pass
class Tenant(Base):
    __tablename__ = "tenants"
    id = mapped_column(String(36) , primary_key = True ,default = lambda :str(uuid.uuid4()))
    name = mapped_column(String(50))
    key_hash = mapped_column(String(100),nullable=False)
    quota_limit = mapped_column(Integer ,default=100)
    created_at = mapped_column(DateTime, default=datetime.datetime.now(datetime.timezone.utc))

class User (Base):
    __tablename__ = "users"
    id = mapped_column(String(36), primary_key=True , default = lambda :str(uuid.uuid4()))
    tenant_id = mapped_column(String(36),ForeignKey("tenants.id"),nullable = False , index = True)
    email = mapped_column(String(50),unique= True, nullable = False)
    password_hash = mapped_column(String(100) , nullable = False)
    created_at = mapped_column(DateTime, default=datetime.datetime.now(datetime.timezone.utc))