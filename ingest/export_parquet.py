"""Export d'un jour de staging.commandes_raw en Parquet sur MinIO.

Clé : staging/commandes_raw/dt=AAAA-MM-JJ/part-<run_id>.parquet dans le bucket
landing. Un export relancé ajoute un nouveau fichier, il n'écrase jamais.

    python -m ingest.export_parquet                    # aujourd'hui (UTC)
    python -m ingest.export_parquet --date 2026-12-14
"""
import argparse
import io
import logging
from datetime import datetime, timezone

import boto3
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from botocore.exceptions import ClientError

from ingest import config
from ingest.db import connect
from ingest.logs import setup_logging
from ingest.store import new_run_id

PREFIX = "staging/commandes_raw"

QUERY = """
    SELECT id, source, endpoint, external_id,
           SYS_EXTRACT_UTC(ingested_at) AS ingested_at,
           run_id, JSON_SERIALIZE(payload) AS payload, payload_hash
    FROM commandes_raw
    WHERE TO_CHAR(SYS_EXTRACT_UTC(ingested_at), 'YYYY-MM-DD') = :jour
    ORDER BY id
"""

log = logging.getLogger("export_parquet")


def s3_client():
    return boto3.client(
        "s3",
        endpoint_url=config.get("MINIO_ENDPOINT"),
        aws_access_key_id=config.get("MINIO_ACCESS_KEY"),
        aws_secret_access_key=config.get("MINIO_SECRET_KEY"),
        region_name="us-east-1",
    )


def read_day(conn, jour: str) -> pd.DataFrame:
    with conn.cursor() as cur:
        cur.execute(QUERY, {"jour": jour})
        columns = [d[0].lower() for d in cur.description]
        rows = cur.fetchall()
    df = pd.DataFrame(rows, columns=columns)
    if not df.empty:
        df["ingested_at"] = pd.to_datetime(df["ingested_at"]).dt.tz_localize("UTC")
        df["id"] = df["id"].astype("int64")
    return df


def to_parquet_bytes(df: pd.DataFrame) -> bytes:
    buf = io.BytesIO()
    pq.write_table(pa.Table.from_pandas(df, preserve_index=False), buf, compression="snappy")
    return buf.getvalue()


def ensure_bucket(s3, bucket: str) -> None:
    try:
        s3.head_bucket(Bucket=bucket)
    except ClientError:
        s3.create_bucket(Bucket=bucket)
        log.info("bucket créé : %s", bucket)


def upload_new(s3, bucket: str, key: str, data: bytes) -> None:
    """Refuse d'écraser un fichier existant."""
    try:
        s3.head_object(Bucket=bucket, Key=key)
    except ClientError:
        s3.put_object(Bucket=bucket, Key=key, Body=data)
        return
    raise FileExistsError(f"s3://{bucket}/{key} existe déjà : on n'écrase jamais")


def main() -> None:
    setup_logging()
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=f"{datetime.now(timezone.utc):%Y-%m-%d}")
    jour = parser.parse_args().date

    with connect() as conn:
        df = read_day(conn, jour)
    if df.empty:
        print(f"aucune ligne ingérée le {jour} : pas de fichier")
        return

    run_id = new_run_id()
    bucket = config.get("MINIO_BUCKET")
    key = f"{PREFIX}/dt={jour}/part-{run_id}.parquet"
    data = to_parquet_bytes(df)

    s3 = s3_client()
    ensure_bucket(s3, bucket)
    upload_new(s3, bucket, key, data)
    log.info("déposé : s3://%s/%s", bucket, key)

    # Relecture depuis MinIO, et comparaison avec le même lot en CSV.
    relu = pq.read_table(io.BytesIO(s3.get_object(Bucket=bucket, Key=key)["Body"].read()))
    taille_csv = len(df.to_csv(index=False).encode())
    print(f"fichier   : s3://{bucket}/{key}")
    print(f"lignes    : {relu.num_rows} relues ({len(df)} exportées)")
    print(f"parquet   : {len(data):,} octets".replace(",", " "))
    print(f"csv       : {taille_csv:,} octets".replace(",", " "))
    print(f"rapport   : le CSV est {taille_csv / len(data):.1f} fois plus gros")


if __name__ == "__main__":
    main()
