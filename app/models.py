from  sqlalchemy.orm import DeclarativeBase,mapped_column
from sqlalchemy import Integer, String ,DateTime , ForeignKey ,Date
from sqlalchemy import UniqueConstraint ,Text

import datetime
import uuid

class Base(DeclarativeBase):
    pass
class Tenant(Base):
    __tablename__ = "tenants"
    id = mapped_column(String(36) , primary_key = True ,default = lambda :str(uuid.uuid4()))
    name = mapped_column(String(50))
    key_hash = mapped_column(String(100),nullable=False ,unique=True)
    quota_limit = mapped_column(Integer ,default=100)
    created_at = mapped_column(DateTime, default=datetime.datetime.now(datetime.timezone.utc))

class User (Base):
    __tablename__ = "users"
    id = mapped_column(String(36), primary_key=True , default = lambda :str(uuid.uuid4()))
    tenant_id = mapped_column(String(36),ForeignKey("tenants.id"),nullable = False , index = True)
    email = mapped_column(String(255),unique= True, nullable = False)
    password_hash = mapped_column(String(255) , nullable = False)   # pbkdf2 needs 111+ chars
    created_at = mapped_column(DateTime, default=datetime.datetime.now(datetime.timezone.utc))

class Documents(Base):
    __tablename__ = "documents"
    id = mapped_column(String(36), primary_key=True , default = lambda :str(uuid.uuid4()))
    tenant_id = mapped_column(String(36),ForeignKey("tenants.id"),nullable = False , index = True)
    file_name = mapped_column(String(255) , nullable = False)
    file_path = mapped_column(String(255) , nullable = False)
    sha256 = mapped_column(String(64),nullable = False )
    status = mapped_column(String(20),default = "pending" ,nullable = False )
    size_bytes = mapped_column(Integer ,nullable = False)
    error = mapped_column(String(500),nullable = True)
    created_at = mapped_column(DateTime, default=datetime.datetime.now(datetime.timezone.utc))

    __table_args__ = (UniqueConstraint("tenant_id" , "sha256",name = "uq_tenant_document"),)
    
class Chats(Base):
    __tablename__ = "chats"
    id = mapped_column(String(36), primary_key=True , default = lambda :str(uuid.uuid4()))
    tenant_id = mapped_column(String(36),ForeignKey("tenants.id"),nullable = False , index = True)
    user_id = mapped_column( String(36),ForeignKey("users.id"),index = True,nullable = True)
    title = mapped_column(String(255),nullable = True)
    created_at = mapped_column(DateTime, default=datetime.datetime.now(datetime.timezone.utc))

class Messages (Base):
    __tablename__ = "messages"
    id = mapped_column(String(36), primary_key=True , default = lambda :str(uuid.uuid4()))
    chat_id = mapped_column(String(36),ForeignKey("chats.id"),nullable = False , index = True)
    role = mapped_column(String(20),nullable = False)
    content = mapped_column(Text,nullable = False)
    citations = mapped_column(Text, nullable = True ,)
    tokens_used = mapped_column(Integer , nullable = True)
    created_at = mapped_column(DateTime, default=datetime.datetime.now(datetime.timezone.utc))
    
class Usage(Base):
    __tablename__ = "usage"
    id = mapped_column(String(36), primary_key=True , default = lambda :str(uuid.uuid4()))
    tenant_id = mapped_column(String(36),ForeignKey("tenants.id"),nullable = False , index = True)
    user_id = mapped_column(String(36) ,ForeignKey("users.id"), nullable=True, index=True)
    day = mapped_column(Date,nullable = False)
    tokens_used = mapped_column(Integer,default = 0)
    queries_used = mapped_column(Integer ,default = 0)

    __table_args__ = (UniqueConstraint("tenant_id", "user_id", "day"),)
    
    
from pgvector.sqlalchemy import Vector


class Chunks(Base):
    __tablename__ = "chunks"
    id = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False, index=True)
    document_id = mapped_column(String(36), ForeignKey("documents.id"), nullable=False, index=True)
    chunk_index = mapped_column(Integer, nullable=False)       # order within doc
    text = mapped_column(Text, nullable=False)
    page_no = mapped_column(Integer, nullable=True)            # for citations
    # line 81: 1536 → 384
    embedding = mapped_column(Vector(384), nullable=False)     # ← the magic column