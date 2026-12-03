"""FastAPI API with PostgreSQL, password hashing, role-based access and CRM outbox."""
import os, json, hashlib, secrets, hmac, re
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from fastapi import FastAPI, HTTPException, Header, Depends
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, EmailStr, Field
import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
BASE = Path(__file__).resolve().parent
def db():
    return psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row)
def password_hash(p, salt=None):
    salt = salt or secrets.token_hex(16)
    return salt + ":" + hashlib.pbkdf2_hmac("sha256",p.encode(),bytes.fromhex(salt),600_000).hex()
def check_password(p, value):
    return hmac.compare_digest(password_hash(p,value.split(":")[0]),value)
def digest(t):
    return hashlib.sha256(t.encode()).hexdigest()
@asynccontextmanager
async def lifespan(app):
    with db() as c:
        c.execute((BASE/"schema.sql").read_text())
        for p in json.loads((BASE/"seed.json").read_text()):
            c.execute("INSERT INTO properties(id,payload) VALUES(%s,%s) ON CONFLICT DO NOTHING",(p["id"],Jsonb(p)))
        email,password=os.getenv("ADMIN_EMAIL"),os.getenv("ADMIN_PASSWORD")
        if email and password:
            if len(password)<12: raise RuntimeError("ADMIN_PASSWORD must contain at least 12 characters")
            c.execute("INSERT INTO users(email,password_hash,role) VALUES(%s,%s,'admin') ON CONFLICT DO NOTHING",(email.lower(),password_hash(password)))
    yield
app=FastAPI(title="KONTUR Estate API",version="2.0",lifespan=lifespan)
class Credentials(BaseModel):
    email: EmailStr
    password: str=Field(min_length=10,max_length=128)
class Lead(BaseModel):
    name: str=Field(min_length=2,max_length=100)
    email: EmailStr
    property_id: str|None=None
    message: str=Field(min_length=1,max_length=1000)
    consent: Literal[True]
class LeadStatus(BaseModel):
    status: Literal["new","contacted","viewing","closed"]
class PropertyStatus(BaseModel):
    status: Literal["available","reserved","sold"]
def session(c,user_id):
    token=secrets.token_urlsafe(32)
    c.execute("INSERT INTO sessions(token_hash,user_id,expires_at) VALUES(%s,%s,now()+interval '12 hours')",(digest(token),user_id))
    return {"token":token}
def optional_user(authorization: str|None=Header(default=None)):
    if not authorization: return None
    if not authorization.startswith("Bearer "): raise HTTPException(401,"Invalid session")
    with db() as c:
        u=c.execute("SELECT u.id,u.email,u.role FROM sessions s JOIN users u ON u.id=s.user_id WHERE token_hash=%s AND expires_at>now()",(digest(authorization[7:]),)).fetchone()
    if not u: raise HTTPException(401,"Invalid session")
    return u
def require_user(u=Depends(optional_user)):
    if not u: raise HTTPException(401,"Login required")
    return u
def require_admin(u=Depends(require_user)):
    if u["role"]!="admin": raise HTTPException(403,"Admin role required")
    return u
@app.get("/api/health")
def health():
    with db() as c: c.execute("SELECT 1")
    return {"status":"ok"}
@app.post("/api/auth/register",status_code=201)
def register(b:Credentials):
    with db() as c:
        u=c.execute("INSERT INTO users(email,password_hash) VALUES(%s,%s) ON CONFLICT DO NOTHING RETURNING id",(b.email.lower(),password_hash(b.password))).fetchone()
        if not u: raise HTTPException(409,"Email already registered")
        return session(c,u["id"])
@app.post("/api/auth/login")
def login(b:Credentials):
    with db() as c:
        u=c.execute("SELECT id,password_hash FROM users WHERE email=%s",(b.email.lower(),)).fetchone()
        if not u or not check_password(b.password,u["password_hash"]): raise HTTPException(401,"Invalid credentials")
        return session(c,u["id"])
@app.post("/api/logout")
def logout(u=Depends(require_user),authorization:str=Header()):
    with db() as c: c.execute("DELETE FROM sessions WHERE token_hash=%s",(digest(authorization[7:]),))
    return {"ok":True}
@app.get("/api/me")
def me(u=Depends(require_user)): return u
def listings():
    with db() as c:
        return [{**r["payload"],"status":r["status"]} for r in c.execute("SELECT payload,status FROM properties ORDER BY id").fetchall()]
@app.get("/api/properties")
def properties(): return listings()
@app.post("/api/leads",status_code=201)
def create_lead(b:Lead,u=Depends(optional_user)):
    with db() as c:
        if b.property_id and not c.execute("SELECT 1 FROM properties WHERE id=%s",(b.property_id,)).fetchone(): raise HTTPException(404,"Property not found")
        row=c.execute("INSERT INTO leads(user_id,name,email,property_id,message) VALUES(%s,%s,%s,%s,%s) RETURNING id,status",(u["id"] if u else None,b.name,b.email,b.property_id or None,b.message)).fetchone()
        c.execute("INSERT INTO crm_outbox(lead_id) VALUES(%s)",(row["id"],))
        return row
@app.get("/api/me/leads")
def my_leads(u=Depends(require_user)):
    with db() as c: return c.execute("SELECT * FROM leads WHERE user_id=%s ORDER BY id DESC",(u["id"],)).fetchall()
@app.get("/api/admin/leads")
def all_leads(u=Depends(require_admin)):
    with db() as c: return c.execute("SELECT * FROM leads ORDER BY id DESC").fetchall()
@app.patch("/api/admin/leads/{lead_id}")
def update_lead(lead_id:int,b:LeadStatus,u=Depends(require_admin)):
    with db() as c:
        r=c.execute("UPDATE leads SET status=%s WHERE id=%s RETURNING id,status",(b.status,lead_id)).fetchone()
        if not r: raise HTTPException(404,"Lead not found")
        return r
@app.get("/api/admin/properties")
def admin_properties(u=Depends(require_admin)): return listings()
@app.patch("/api/admin/properties/{property_id}")
def update_property(property_id:str,b:PropertyStatus,u=Depends(require_admin)):
    with db() as c:
        r=c.execute("UPDATE properties SET status=%s WHERE id=%s RETURNING id,status",(b.status,property_id)).fetchone()
        if not r: raise HTTPException(404,"Property not found")
        return r
@app.get("/api/admin/crm")
def crm_state(u=Depends(require_admin)):
    with db() as c: return c.execute("SELECT state,count(*) AS total FROM crm_outbox GROUP BY state").fetchall()
@app.get("/",include_in_schema=False)
def home(): return RedirectResponse("/app/index.html")
app.mount("/app",StaticFiles(directory=BASE.parent/"docs",html=True),name="site")
