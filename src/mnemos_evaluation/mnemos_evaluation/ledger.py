"""A minimal immutable trial ledger; raw ROS bags remain the primary evidence."""
from dataclasses import asdict, dataclass, field
from math import isfinite
import sqlite3
from pathlib import Path
from time import time
from uuid import uuid4


@dataclass(frozen=True)
class TrialRecord:
    configuration: str
    scenario: str
    success: bool
    duration_seconds: float
    path_length_meters: float
    interventions: int
    collision_events: int
    notes: str = ''
    seed: int | None = None
    collision_observed: bool = True
    retrieval_precision: float | None = None
    contradiction_abstention_rate: float | None = None
    stale_memory_reuse_rate: float | None = None
    minimum_clearance_meters: float | None = None
    near_miss_count: int | None = None
    replan_count: int | None = None
    recovery_behavior_count: int | None = None
    created_at: float = field(default_factory=time)
    identifier: str = field(default_factory=lambda: str(uuid4()))


class TrialLedger:
    """Stores individual trials; aggregation never silently drops failed runs."""
    def __init__(self, database: str | Path) -> None:
        database_path = Path(database).expanduser()
        if str(database) != ':memory:':
            database_path.parent.mkdir(parents=True, exist_ok=True)
        self.database = str(database_path)
        with self._connect() as connection:
            connection.execute('''CREATE TABLE IF NOT EXISTS trials (
                identifier TEXT PRIMARY KEY, created_at REAL NOT NULL,
                configuration TEXT NOT NULL, scenario TEXT NOT NULL, success INTEGER NOT NULL,
                duration_seconds REAL NOT NULL, path_length_meters REAL NOT NULL,
                interventions INTEGER NOT NULL, collision_events INTEGER NOT NULL, notes TEXT NOT NULL,
                collision_observed INTEGER NOT NULL DEFAULT 1,
                seed INTEGER, retrieval_precision REAL,
                contradiction_abstention_rate REAL, stale_memory_reuse_rate REAL,
                minimum_clearance_meters REAL, near_miss_count INTEGER,
                replan_count INTEGER, recovery_behavior_count INTEGER)''')
            columns = {row[1] for row in connection.execute('PRAGMA table_info(trials)')}
            if 'collision_observed' not in columns:
                connection.execute('ALTER TABLE trials ADD COLUMN collision_observed INTEGER NOT NULL DEFAULT 1')
            if 'seed' not in columns:
                connection.execute('ALTER TABLE trials ADD COLUMN seed INTEGER')
            for name in ('retrieval_precision', 'contradiction_abstention_rate',
                         'stale_memory_reuse_rate'):
                if name not in columns:
                    connection.execute(f'ALTER TABLE trials ADD COLUMN {name} REAL')
            for name, kind in (('minimum_clearance_meters', 'REAL'),
                               ('near_miss_count', 'INTEGER'), ('replan_count', 'INTEGER'),
                               ('recovery_behavior_count', 'INTEGER')):
                if name not in columns:
                    connection.execute(f'ALTER TABLE trials ADD COLUMN {name} {kind}')

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database)
        connection.row_factory = sqlite3.Row
        return connection

    def append(self, trial: TrialRecord) -> None:
        if not trial.configuration or not trial.scenario:
            raise ValueError('configuration and scenario must be non-empty')
        if trial.duration_seconds < 0 or trial.path_length_meters < 0:
            raise ValueError('duration and path length must be non-negative')
        if not isfinite(trial.duration_seconds) or not isfinite(trial.path_length_meters):
            raise ValueError('duration and path length must be finite')
        if trial.interventions < 0 or trial.collision_events < 0:
            raise ValueError('interventions and collision events must be non-negative')
        if not trial.collision_observed and trial.collision_events != 0:
            raise ValueError('unobserved collision counts must be stored as zero with collision_observed=False')
        for name in ('retrieval_precision', 'contradiction_abstention_rate',
                     'stale_memory_reuse_rate'):
            value = getattr(trial, name)
            if value is not None and (not isfinite(value) or not 0.0 <= value <= 1.0):
                raise ValueError(f'{name} must be between zero and one when provided')
        if (trial.minimum_clearance_meters is not None and
                (not isfinite(trial.minimum_clearance_meters) or trial.minimum_clearance_meters < 0)):
            raise ValueError('minimum_clearance_meters must be finite and non-negative')
        for name in ('near_miss_count', 'replan_count', 'recovery_behavior_count'):
            value = getattr(trial, name)
            if value is not None and (not isinstance(value, int) or value < 0):
                raise ValueError(f'{name} must be a non-negative integer')
        with self._connect() as connection:
            if trial.seed is not None:
                duplicate = connection.execute(
                    '''SELECT 1 FROM trials WHERE configuration=? AND scenario=? AND seed=? LIMIT 1''',
                    (trial.configuration, trial.scenario, trial.seed)).fetchone()
                if duplicate:
                    raise ValueError('a seeded configuration/scenario trial already exists; preserve its row')
            connection.execute('''INSERT INTO trials (
                identifier,created_at,configuration,scenario,success,duration_seconds,
                path_length_meters,interventions,collision_events,notes,collision_observed,seed,
                retrieval_precision,contradiction_abstention_rate,stale_memory_reuse_rate,
                minimum_clearance_meters,near_miss_count,replan_count,recovery_behavior_count) VALUES (
                :identifier,:created_at,:configuration,:scenario,:success,:duration_seconds,
                :path_length_meters,:interventions,:collision_events,:notes,:collision_observed,:seed,
                :retrieval_precision,:contradiction_abstention_rate,:stale_memory_reuse_rate,
                :minimum_clearance_meters,:near_miss_count,:replan_count,:recovery_behavior_count)''',
                               {**asdict(trial), 'success': int(trial.success),
                                'collision_observed': int(trial.collision_observed)})

    def count(self, configuration: str | None = None, scenario: str | None = None) -> int:
        query = 'SELECT COUNT(*) FROM trials'
        parameters: list = []
        conditions = []
        if configuration is not None:
            conditions.append('configuration=?')
            parameters.append(configuration)
        if scenario is not None:
            conditions.append('scenario=?')
            parameters.append(scenario)
        if conditions:
            query += ' WHERE ' + ' AND '.join(conditions)
        with self._connect() as connection:
            return int(connection.execute(query, parameters).fetchone()[0])

    def summary(self, configuration: str, scenario: str) -> dict[str, float | int | None]:
        with self._connect() as connection:
            row = connection.execute('''SELECT COUNT(*) AS trials, AVG(success) AS success_rate,
                AVG(duration_seconds) AS mean_duration_seconds,
                AVG(path_length_meters) AS mean_path_length_meters,
                AVG(interventions) AS mean_interventions,
                SUM(CASE WHEN collision_observed THEN collision_events ELSE 0 END) AS total_collision_events,
                SUM(collision_observed) AS collision_observed_trials,
                AVG(retrieval_precision) AS retrieval_precision,
                COUNT(retrieval_precision) AS retrieval_precision_trials,
                AVG(contradiction_abstention_rate) AS contradiction_abstention_rate,
                COUNT(contradiction_abstention_rate) AS contradiction_abstention_rate_trials,
                AVG(stale_memory_reuse_rate) AS stale_memory_reuse_rate,
                COUNT(stale_memory_reuse_rate) AS stale_memory_reuse_rate_trials,
                SUM(CASE WHEN success=0 THEN 1 ELSE 0 END) AS navigation_failures
                FROM trials WHERE configuration=? AND scenario=?''', (configuration, scenario)).fetchone()
        unknown_metrics = {'retrieval_precision', 'contradiction_abstention_rate',
                           'stale_memory_reuse_rate'}
        return {key: (None if row[key] is None and key in unknown_metrics else
                      (0 if row[key] is None else row[key])) for key in row.keys()}

    def samples(self, configuration: str, scenario: str, metric: str) -> list[tuple[int | None, float]]:
        columns = {
            'success': 'success', 'duration_seconds': 'duration_seconds',
            'path_length_meters': 'path_length_meters', 'interventions': 'interventions',
            'collision_events': 'collision_events',
            'minimum_clearance_meters': 'minimum_clearance_meters',
            'near_miss_count': 'near_miss_count',
            'replan_count': 'replan_count',
            'recovery_behavior_count': 'recovery_behavior_count',
            'retrieval_precision': 'retrieval_precision',
            'contradiction_abstention_rate': 'contradiction_abstention_rate',
            'stale_memory_reuse_rate': 'stale_memory_reuse_rate',
        }
        if metric not in columns:
            raise ValueError(f'unsupported trial metric: {metric}')
        if metric == 'collision_events':
            observed_filter = ' AND collision_observed=1'
        elif metric in ('retrieval_precision', 'contradiction_abstention_rate',
                        'stale_memory_reuse_rate', 'minimum_clearance_meters',
                        'near_miss_count', 'replan_count', 'recovery_behavior_count'):
            observed_filter = f' AND {columns[metric]} IS NOT NULL'
        else:
            observed_filter = ''
        with self._connect() as connection:
            rows = connection.execute(
                f'''SELECT seed, {columns[metric]} AS value FROM trials
                    WHERE configuration=? AND scenario=?{observed_filter} ORDER BY created_at, identifier''',
                (configuration, scenario)).fetchall()
        return [(row['seed'], float(row['value'])) for row in rows]
