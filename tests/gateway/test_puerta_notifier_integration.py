"""Rama real del notifier: archivos, cursor y bloqueos. Sin Telegram real."""
import asyncio
import sys
from pathlib import Path
from unittest.mock import AsyncMock
sys.path.insert(0,'/Users/Bianka/.hermes/hermes-agent')
from gateway.config import Platform
from gateway.run import GatewayRunner
from gateway.kanban_watchers_notifier import _KanbanNotification
from hermes_cli import kanban_db as kb,kanban_db_connect as kbc,kanban_db_notify as kbn

class Adapter:
    def __init__(self):self.sent=[];self.docs=[]
    async def send(self,chat_id,text,metadata=None):self.sent.append(text)
    def extract_local_files(self,text):return ([],text)
    async def send_document(self,**kw):self.docs.append(kw)


def case(tmp_path,monkeypatch,kind='completed'):
    monkeypatch.setenv('HERMES_KANBAN_DB',str(tmp_path/'board.db'));kb.init_db()
    c=kbc.connect();tid=kb.create_task(c,title='Revisión',assignee='worker')
    kbn.add_notify_sub(c,task_id=tid,platform='telegram',chat_id='chat-falso',delivery_mode='notify')
    artefacto=tmp_path/'resultado.txt';artefacto.write_text('prueba de entrega')
    if kind=='completed':kb.complete_task(c,tid,summary='Terminado',metadata={'artifacts':[str(artefacto)]})
    else:kb.block_task(c,tid,reason='Se necesita decidir si activar',kind='needs_input')
    sub=kbn.list_notify_subs(c)[0]
    old,cursor,events=kbn.claim_unseen_events_for_sub(c,task_id=tid,platform='telegram',chat_id='chat-falso',kinds=['completed','blocked'])
    task=kb.get_task(c,tid);c.close()
    adapter=Adapter();runner=GatewayRunner.__new__(GatewayRunner);runner.adapters={Platform.TELEGRAM:adapter};runner._kanban_sub_fail_counts={}
    from gateway import kanban_watchers_notifier as n,puerta_encargos_notifications as bridge
    monkeypatch.setattr(n,'_adapter_for_subscription',lambda *a:adapter)
    monkeypatch.setattr(bridge,'estado_cierre',lambda *a:'entregado')
    # El almacenamiento sigue real y temporal; solo se exime la política de adjuntos del home real.
    from gateway.platforms.base import BasePlatformAdapter
    monkeypatch.setattr(BasePlatformAdapter,'filter_local_delivery_paths',staticmethod(lambda p:p))
    d=dict(sub=sub,old_cursor=old,cursor=cursor,events=events,task=task,board='encargos')
    return _KanbanNotification(runner,d,platform_cls=Platform,sub_fail_counts={}),adapter,tid,cursor,artefacto


def test_duplicado_real_entrega_artefacto_y_avanza(tmp_path,monkeypatch):
    n,a,tid,cursor,artefacto=case(tmp_path,monkeypatch)
    asyncio.run(n.deliver())
    assert not a.sent
    assert len(a.docs)==1 and a.docs[0]['file_path']==str(artefacto)
    c=kbc.connect();sub=kbn.list_notify_subs(c)[0]
    assert sub['last_event_id']==cursor
    _,events=kbn.unseen_events_for_sub(c,task_id=tid,platform='telegram',chat_id='chat-falso',kinds=['completed']);c.close()
    assert events==[]


def test_no_silencia_bloqueo_si_habia_cierre(tmp_path,monkeypatch):
    n,a,_tid,_cursor,_artefacto=case(tmp_path,monkeypatch,'blocked')
    asyncio.run(n.deliver())
    assert len(a.sent)==1 and 'bloqueado' in a.sent[0]
    assert 'No tienes que hacer nada' not in a.sent[0]


def test_cierre_pendiente_rebobina_sin_enviar(tmp_path,monkeypatch):
    n,a,_tid,_cursor,_artefacto=case(tmp_path,monkeypatch)
    from gateway import puerta_encargos_notifications as bridge
    monkeypatch.setattr(bridge,'estado_cierre',lambda *a:'pendiente')
    asyncio.run(n.deliver())
    c=kbc.connect();sub=kbn.list_notify_subs(c)[0];c.close()
    assert sub['last_event_id']==n.d['old_cursor']
    assert not a.sent and not a.docs
