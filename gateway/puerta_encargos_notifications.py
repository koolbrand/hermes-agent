"""Puente de solo lectura: un cierre de La Puerta entregado no se duplica en Kanban.

No importa Puerta ni modifica permisos/destinos. Desconocido falla visible, nunca
silencia errores, bloqueos, tareas no vinculadas o cierres de otro destinatario.
"""
from pathlib import Path
import sqlite3

DB = Path('/Users/Bianka/puerta/data/auditoria.db')

def estado_cierre(tarea: str, chat: str, db: Path = DB) -> str:
    try:
        con=sqlite3.connect(f'{Path(db).as_uri()}?mode=ro',uri=True,timeout=2)
        try:
            row=con.execute("SELECT a.enviado,a.chat FROM encargos e JOIN encargo_avisos a "
                "ON a.encargo=e.id AND a.clave='cierre:'||e.id "
                "WHERE e.tarea=? AND e.estado IN ('hecho','no_conseguido')",(tarea,)).fetchone()
        finally:
            con.close()
        if not row or str(row[1]) != str(chat):
            return 'ajeno'
        return 'entregado' if row[0] is not None else 'pendiente'
    except (sqlite3.Error,ValueError,OSError):
        return 'desconocido'


def aviso_evento(kind: str, summary: str = '', reason: str = '') -> str:
    """Fallback humano solo en el tablero encargos; detalle vive en panel autenticado."""
    import importlib.util
    spec=importlib.util.spec_from_file_location('_kanban_formato',Path('/Users/Bianka/.hermes/scripts/telegram_formato.py'))
    if spec is None or spec.loader is None:
        raise RuntimeError('Formateador no disponible')
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    estados={
        'completed':('Trabajo terminado; revisa el resultado y sus límites.','Pídeme el detalle para decidir el siguiente paso.'),
        'blocked':('Trabajo bloqueado; falta una decisión o un requisito.','Pídeme el bloqueo concreto para desbloquearlo.'),
        'timed_out':('Trabajo interrumpido por su límite de tiempo.','Decide si quieres reintentar tras revisar el detalle.'),
        'crashed':('La ejecución se interrumpió por un error.','Pídeme el diagnóstico antes de reintentar.'),
        'gave_up':('Objetivo no conseguido.','Revisa conmigo el bloqueo y la alternativa.'),
        'review_requested':('Implementación preparada; pendiente de revisión.','Revisa el entregable antes de darlo por aprobado.'),
        'changes_requested':('Revisión terminada; hay cambios pendientes.','Pídeme los cambios requeridos si necesitas decidir.'),
        'block_loop_detected':('El mismo bloqueo se repite.','Decide conmigo cómo resolver el bloqueo.'),
    }
    estado,accion=estados.get(kind,('El encargo cambió de estado.','Consulta el detalle si necesitas tomar una decisión.'))
    # Un resumen legado excesivo nunca se recorta a ciegas. Permanece íntegro en Kanban.
    novedad='El resultado completo está guardado en el panel de encargos.'
    candidato=' '.join((summary or reason or '').split())
    if candidato and len(candidato)<=240:
        novedad=candidato
    return m.decision(titulo='Encargo · actualización',estado=estado,
        impacto='Este estado no acredita por sí solo una incidencia resuelta.',
        novedad=novedad,recomendacion='Revisar evidencia y límites antes de actuar.',
        accion=accion,sin_accion=False,detalle='Detalle íntegro en el panel de encargos o pidiéndomelo.')
