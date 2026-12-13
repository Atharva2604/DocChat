from typing import Any , Literal
from pydantic import BaseModel
from sentence_transformers import SentenceTransformer
from arq.connections import RedisSettings

from app.db import SessionLocal
from app.models import Documents, Chunks

import random

from app.parsing import parse_file
from app.chunking import chunk_text

import os
from dotenv import load_dotenv

load_dotenv() 

async def startup(ctx):
    ctx["embedder"] = SentenceTransformer("all-MiniLM-L6-v2")

async def shutdown(ctx):
    pass
async def process_document(ctx , document_id):
    db = SessionLocal()
    try :
        doc = db.get(Documents,document_id)
        if not doc or doc.status == "ready":
            return 
        doc.status = "processing"
        db.commit()

        try :

            ### 1. read file bytes from doc.file_path
            # 2. parse by doc.file_name ext → plain text
            # 3. pieces = chunk_text(text)
            # 4. vectors = embed via ctx["openai"] (fake random first!)
            # 5. INSERT Chunks rows (doc.id, tenant_id, index, text, vector)
            # 6. doc.status = "ready"
            ###

            text = parse_file (doc.file_path)    #1
            pieces = chunk_text (text , size = 800 ) #2
            vectors = ctx["embedder"].encode(
            pieces,
            normalize_embeddings=True,     # unit-length vectors → clean cosine similarity
            ).tolist() #4
  
            #5
            for i, (piece, vec) in enumerate(zip(pieces, vectors)):
                db.add(Chunks(
                    document_id=doc.id,        # FK column name (not doc_id!)
                    tenant_id=doc.tenant_id,
                    chunk_index=i,
                    text=piece,
                    embedding=vec,             # model column is 'embedding' (not vector)
                ))
            doc.status = "ready" #6
            db.commit()

        except Exception as e:
                    db.rollback()
                    doc.status = "failed"
                    doc.error = str(e)[:500]
                    db.commit()
    finally:
            db.close()

class WorkerSettings:
    functions = [process_document]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings()            # defaults → localhost:6379
    max_tries = 3  

    
    
 


