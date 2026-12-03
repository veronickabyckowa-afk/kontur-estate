"""One-way Bitrix24 lead delivery. At-least-once: investigate ambiguous timeouts before retries."""
import os,time
import httpx
from main import db
def deliver():
    webhook=os.environ["BITRIX_WEBHOOK"].rstrip("/")
    if not webhook.startswith("https://"): raise RuntimeError("HTTPS webhook required")
    with db() as c:
        r=c.execute("SELECT o.id,o.attempts,l.* FROM crm_outbox o JOIN leads l ON l.id=o.lead_id WHERE o.state='pending' AND o.next_attempt<=now() ORDER BY o.id LIMIT 1 FOR UPDATE OF o SKIP LOCKED").fetchone()
        if not r:return False
        # Lead id is selected explicitly to avoid ambiguous duplicate column names.
        oid=c.execute("SELECT id FROM crm_outbox WHERE lead_id=%s",(r["id"],)).fetchone()["id"]
        try:
            response=httpx.post(webhook+"/crm.lead.add.json",json={"fields":{"TITLE":"КОНТУР / "+str(r["id"]),"NAME":r["name"],"EMAIL":[{"VALUE":r["email"],"VALUE_TYPE":"WORK"}],"COMMENTS":r["message"],"ORIGINATOR_ID":"KONTUR","ORIGIN_ID":str(r["id"])}},timeout=15)
            response.raise_for_status()
            payload=response.json()
            if not payload.get("result"):raise ValueError("CRM rejected lead")
            c.execute("UPDATE crm_outbox SET state='sent',remote_id=%s,attempts=attempts+1 WHERE id=%s",(str(payload["result"]),oid))
        except (httpx.TimeoutException,httpx.TransportError):
            # Remote outcome is unknown; stop for manual reconciliation to avoid blind duplicates.
            c.execute("UPDATE crm_outbox SET state='failed',attempts=attempts+1,last_error='Unknown remote outcome; reconcile manually' WHERE id=%s",(oid,))
        except Exception:
            c.execute("UPDATE crm_outbox SET attempts=attempts+1,state=CASE WHEN attempts>=4 THEN 'failed' ELSE 'pending' END,next_attempt=now()+interval '5 minutes',last_error='CRM request rejected' WHERE id=%s",(oid,))
        return True
if __name__=="__main__":
    while True:
        if not deliver():time.sleep(5)
