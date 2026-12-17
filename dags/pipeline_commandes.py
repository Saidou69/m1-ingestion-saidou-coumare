"""pipeline_commandes : commandes PostgreSQL et stations Vélib', une fois par jour.

Ce fichier dit QUAND et DANS QUEL ORDRE. Le travail est dans ingest/pipeline.py :
chaque tâche importe une fonction et l'appelle avec la période du run.
"""
import logging
from datetime import timedelta
from pathlib import Path

import pendulum
from airflow.providers.standard.operators.empty import EmptyOperator
from airflow.sdk import Variable, dag, task
from airflow.timetables.interval import CronDataIntervalTimetable

log = logging.getLogger(__name__)
DATA_DIR = Path("/opt/airflow/data")


def alerte_echec(context) -> None:
    """Appelée après le dernier essai d'une tâche, pas à chaque essai raté."""
    from ingest.alertes import ecrire
    ti = context["task_instance"]
    log.error(ecrire(DATA_DIR / "alertes.log", ti.dag_id, ti.task_id, context["run_id"],
                     ti.try_number, context.get("exception")))


default_args = {
    "retries": 3,
    "retry_delay": timedelta(seconds=30),
    "retry_exponential_backoff": True,
    "max_retry_delay": timedelta(minutes=5),
    "execution_timeout": timedelta(minutes=10),
    "on_failure_callback": alerte_echec,
}


@dag(
    dag_id="pipeline_commandes",
    description="Commandes et Vélib' -> staging -> integration -> mart",
    # @daily, avec un run qui couvre la journée de la veille. Écrit en clair parce que
    # schedule="@daily" donne par défaut, dans Airflow 3, une période de durée nulle.
    schedule=CronDataIntervalTimetable("@daily", timezone="UTC"),
    start_date=pendulum.datetime(2026, 11, 1, tz="UTC"),
    catchup=False,
    max_active_runs=1,
    dagrun_timeout=timedelta(hours=1),
    default_args=default_args,
    tags=["m1", "tp4"],
)
def pipeline_commandes():

    @task.sensor(poke_interval=30, timeout=600, mode="reschedule")
    def oracle_disponible() -> bool:
        from ingest.pipeline import oracle_repond
        return oracle_repond()

    @task
    def sources() -> list[str]:
        return Variable.get("pipeline_commandes_config", deserialize_json=True)["sources"]

    @task
    def extraire(source: str, **context) -> dict:
        from ingest import pipeline
        if Variable.get("pipeline_commandes_panne", default="false").lower() == "true":
            raise RuntimeError("Panne simulée (Variable pipeline_commandes_panne=true)")
        return pipeline.extraire(source, context["data_interval_start"],
                                 context["data_interval_end"], DATA_DIR / "pipeline_commandes")

    @task
    def valider(extrait: dict) -> dict:
        from ingest import pipeline
        return pipeline.valider(extrait)

    @task
    def charger_staging(valides: list[dict], **context) -> dict:
        from ingest import pipeline
        return {v["source"]: pipeline.charger(v, context["run_id"]) for v in valides}

    @task.branch
    def y_a_t_il_a_ranger(noms: list[str], **context) -> str:
        from ingest import pipeline
        reste = pipeline.reste_a_ranger(noms, context["data_interval_start"], context["data_interval_end"])
        log.info("lignes de la période pas encore rangées : %d", reste)
        return "transformer_integration" if reste else "rien_a_charger"

    @task
    def transformer_integration(source: str, **context) -> int:
        from ingest import pipeline
        return pipeline.ranger_source(source, context["data_interval_start"], context["data_interval_end"])

    @task
    def construire_mart(source: str) -> int:
        from ingest import pipeline
        return pipeline.repondre_source(source)

    @task(trigger_rule="none_failed_min_one_success")
    def rapport(totaux: dict, **context) -> None:
        log.info("run %s, période %s -> %s : %s", context["run_id"],
                 context["data_interval_start"], context["data_interval_end"], totaux)

    noms = sources()
    extraits = extraire.expand(source=noms)
    totaux = charger_staging(valider.expand(extrait=extraits))
    choix = y_a_t_il_a_ranger(noms)
    integration = transformer_integration.expand(source=noms)
    mart = construire_mart.expand(source=noms)
    rien = EmptyOperator(task_id="rien_a_charger")
    fin = rapport(totaux)

    oracle_disponible() >> extraits
    totaux >> choix >> [integration, rien]
    integration >> mart >> fin
    rien >> fin


pipeline_commandes()
