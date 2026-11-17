import json
from fastapi.testclient import TestClient
from sqlalchemy import select
from app.db import Base, Conversation, Event, Message, Run, Session, User, engine, uid
from app.main import app

def test_restart_marks_interrupted_without_replaying_model_or_tools():
    Base.metadata.drop_all(engine); Base.metadata.create_all(engine)
    with TestClient(app):
        with Session.begin() as db:
            user=db.scalar(select(User))
            conv=Conversation(user_id=user.id); db.add(conv); db.flush()
            run=Run(conversation_id=conv.id,prompt='Hello',request_id=uid()); db.add(run); db.flush()
            db.add(Event(run_id=run.id,sequence=1,payload=json.dumps({'type':'token','text':'Saved partial'})))
            rid,cid,old=run.id,conv.id,conv.session_id
    with TestClient(app):
        with Session() as db:
            assert db.get(Run,rid).status=='interrupted'
            assert db.get(Conversation,cid).session_id != old
            messages=db.scalars(select(Message)).all()
            assert len(messages)==1 and messages[0].content=='Saved partial'
            assert messages[0].status=='interrupted'
            events=db.scalars(select(Event).order_by(Event.sequence)).all()
            assert json.loads(events[-1].payload)['type']=='interrupted'
