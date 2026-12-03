"""HTTP smoke test against an isolated Docker Compose stack; no real CRM calls."""
import json, urllib.request, urllib.error
def req(path,method="GET",body=None,token=None,expected=200):
    headers={"Content-Type":"application/json"}
    if token:headers["Authorization"]="Bearer "+token
    r=urllib.request.Request("http://localhost:8000/api/"+path,data=json.dumps(body).encode() if body is not None else None,headers=headers,method=method)
    try:
        with urllib.request.urlopen(r) as resp:
            assert resp.status==expected,(path,resp.status)
            return json.load(resp)
    except urllib.error.HTTPError as e:
        assert e.code==expected,(path,e.code,e.read())
assert len(req("properties"))==9
buyer=req("auth/register","POST",{"email":"buyer@example.com","password":"TestBuyerPassword123"},expected=201)["token"]
assert req("me",token=buyer)["role"]=="buyer"
req("admin/leads",token=buyer,expected=403)
lead=req("leads","POST",{"name":"Demo buyer","email":"buyer@example.com","property_id":"atelier","message":"Test visit","consent":True},buyer,201)
assert req("me/leads",token=buyer)[0]["id"]==lead["id"]
admin=req("auth/login","POST",{"email":"admin@example.com","password":"TestOnlyPassword123"})["token"]
assert req("admin/leads",token=admin)[0]["id"]==lead["id"]
req("admin/leads/"+str(lead["id"]),"PATCH",{"status":"viewing"},admin)
assert req("me/leads",token=buyer)[0]["status"]=="viewing"
req("admin/properties/atelier","PATCH",{"status":"reserved"},admin)
assert next(p for p in req("properties") if p["id"]=="atelier")["status"]=="reserved"
assert any(r["state"]=="pending" for r in req("admin/crm",token=admin))
req("logout","POST",token=buyer)
req("me",token=buyer,expected=401)
print("OK: auth, authorization, lead lifecycle, property status, CRM queue, logout")
