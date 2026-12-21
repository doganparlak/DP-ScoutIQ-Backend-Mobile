"""Mobile Pro workspace actions; reuse enterprise evidence and mobile credits."""
import hashlib
import json
import math
from api_module.portraits import with_portraits
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session
from api_module.database import get_db
from api_module.utilities import require_auth, is_user_pro, normalize_lang
from api_module.chat_trial import reserve_message, finish_message, refund_message
from matchup_module.comparison import _fetch_player_metadata
from mobile_pro_module.team_fit import TeamFitIn, get_team_fit, target_metrics, metric_families
from mobile_pro_module.strategy_fit import StrategyFitIn, strategy_fit
from mobile_pro_module.league_fit import LeagueFitIn, LeagueFitInsightsIn, league_fit_data, league_fit_insights

from mobile_pro_module.league_metrics import build_league_categories
from mobile_pro_module.discovery import DiscoveryIn, discover_players, discovery_config
from mobile_pro_module.comparison_insights import DiscoveryAnalysisContext, ProComparisonInsightsIn, get_comparison_insights

router = APIRouter(prefix='/pro', tags=['Mobile Pro'])


@router.get('/match-forecast/{fixture_id}')
def match_forecast_access(fixture_id: int, user_id: int = Depends(require_auth), db: Session = Depends(get_db)):
    from .match_forecast import forecast_access
    if fixture_id <= 0:
        raise HTTPException(400, 'Invalid fixture')
    return forecast_access(db, user_id, fixture_id)


@router.post('/match-forecast/{fixture_id}')
def unlock_match_forecast(fixture_id: int, user_id: int = Depends(require_auth), db: Session = Depends(get_db)):
    from .match_forecast import forecast_access
    if fixture_id <= 0:
        raise HTTPException(400, 'Invalid fixture')
    return forecast_access(db, user_id, fixture_id, unlock=True)


class WorkspaceRequest(BaseModel):
    requestId: str = Field(min_length=1, max_length=128)
    sessionId: str = Field(min_length=1, max_length=128)


class InspectIn(WorkspaceRequest):
    discoveryContext: DiscoveryAnalysisContext | None = None
    playerId: int = Field(gt=0)
    strategy: str = Field(default='', max_length=50000)
    includeInsights: bool = True


class TeamRequest(TeamFitIn, WorkspaceRequest):
    pass


class StrategyRequest(StrategyFitIn, WorkspaceRequest):
    pass


class LeagueRequest(LeagueFitIn, WorkspaceRequest):
    pass


class DiscoveryRequest(DiscoveryIn, WorkspaceRequest):
    pass


@router.post('/discovery-config')
def discovery_options(user_id: int = Depends(require_auth)):
    return discovery_config()


@router.post('/discovery')
def discovery(payload: DiscoveryRequest, user_id: int = Depends(require_auth), db: Session = Depends(get_db), accept_language: str | None = Header(default=None)):
    return credited(db, user_id, 'discovery', payload, lambda: discover_players(db, user_id, payload, accept_language), language=accept_language)


def trial_analysis_identity(action, payload, language):
    """Identify the same analysis across workspaces without storing new data."""
    criteria = payload.model_dump(mode='json', exclude={'requestId', 'sessionId'})
    if action == 'inspect':
        # Inspection uses discovery context, not the workspace's strategy.
        criteria.pop('strategy', None)
        # Both app versions share one trial charge and the existing saved results.
        criteria.pop('includeInsights', None)
    if action == 'discovery':
        # Multi-select order does not change the discovery criteria.
        for key in ('roles', 'excludedPlayerKeys'):
            criteria[key] = sorted(criteria.get(key, []))
        for key in ('nationality', 'team', 'league'):
            criteria['filters'][key] = sorted(criteria['filters'].get(key, []))
    identity = json.dumps({'version': 1, 'action': action,
                           'language': normalize_lang(language), 'criteria': criteria},
                          sort_keys=True, ensure_ascii=False)
    request_id = 'pro-analysis-v1:' + hashlib.sha256(identity.encode()).hexdigest()
    return request_id, identity


def credited(db, user_id, action, payload, run, language=None, *, complete_cached=None):
    """Charge once per trial analysis; completed results survive new workspaces."""
    if is_user_pro(db, user_id):
        return {**run(), 'freeChatMessagesRemaining': None}
    request_id, identity = trial_analysis_identity(action, payload, language)
    cached = reserve_message(db, user_id, request_id, identity, 'pro-analysis-v1', None)
    if cached is not None:
        if complete_cached is not None:
            completed = complete_cached(cached)
            if completed is not cached:
                return finish_message(db, user_id, request_id, completed)
        return cached
    try:
        return finish_message(db, user_id, request_id, run())
    except BaseException:
        refund_message(db, user_id, request_id)
        raise


def inspect_player(db, payload):
    try:
        row = _fetch_player_metadata(db, str(payload.playerId))
    except ValueError as exc:
        raise HTTPException(404, 'Selected player not found') from exc
    metadata = dict(row['content'])
    image = db.execute(text("SELECT image_url FROM enterprise_player_portraits WHERE player_id = :id AND image_status = 'available' LIMIT 1"), {'id': metadata.get('player_id')}).scalar()
    if image:
        metadata['image_url'] = image
    values = {name: value for name, value in target_metrics(metadata).items() if math.isfinite(value) and value != 0}
    groups = metric_families(values)
    categories = [{'key': key, 'metrics': [{'metric': name, 'values': [values[name]]} for name in names]}
                  for key, names in groups.items() if key in {'contribution_impact', 'goalkeeping', 'shooting', 'passing', 'defending', 'errors_discipline'} and names]
    return {'row': {'id': row['id'], 'content': metadata}, 'stats': [{'metric': name, 'value': value} for name, value in values.items()], 'insights': {}, 'categories': categories}


@router.get('/players/{player_id}/percentiles')
def player_percentiles(player_id: int, user_id: int = Depends(require_auth), db: Session = Depends(get_db)):
    """Read-only inspection data; no additional trial credit or plan tier."""
    from report_module.percentiles import build_domestic_percentiles
    from report_module.metric_validation import sanitize_percentages
    if player_id <= 0:
        raise HTTPException(422, 'Invalid player ID')
    row = db.execute(text('SELECT metadata FROM player_data WHERE id = :id LIMIT 1'),
                     {'id': player_id}).mappings().first()
    if not row:
        raise HTTPException(404, 'Player not found')
    return sanitize_percentages(build_domestic_percentiles(db, dict(row['metadata'] or {})))


@router.post('/inspect')
def inspect(payload: InspectIn, user_id: int = Depends(require_auth), db: Session = Depends(get_db), accept_language: str | None = Header(default=None)):
    def add_legacy_insights(result):
        if not payload.includeInsights or result.get('insights') or not result.get('categories'):
            return result
        evidence = ProComparisonInsightsIn(
            mode='single', playerIds=[payload.playerId], categories=result['categories'],
            discoveryContext=payload.discoveryContext,
        )
        insights = get_comparison_insights(db, evidence, accept_language)['insights']
        return {**result, 'insights': insights}

    result = credited(
        db, user_id, 'inspect', payload, lambda: add_legacy_insights(inspect_player(db, payload)),
        language=accept_language, complete_cached=add_legacy_insights,
    )
    if payload.includeInsights:
        return result
    return {**result, 'insights': {}, 'stats': [
        metric for metric in result['stats'] if math.isfinite(metric['value']) and metric['value'] != 0
    ]}


@router.post('/team-fit')
@with_portraits
def team_fit(payload: TeamRequest, user_id: int = Depends(require_auth), db: Session = Depends(get_db), accept_language: str | None = Header(default=None)):
    return credited(db, user_id, 'team-fit', payload, lambda: get_team_fit(db, payload, accept_language), language=accept_language)


@router.post('/strategy-fit')
def strategy(payload: StrategyRequest, user_id: int = Depends(require_auth), db: Session = Depends(get_db), accept_language: str | None = Header(default=None)):
    return credited(db, user_id, 'strategy-fit', payload, lambda: strategy_fit(db, user_id, payload, accept_language), language=accept_language)


def assess_league(db, payload, language):
    context = league_fit_data(db, payload)
    candidate = _fetch_player_metadata(db, str(payload.playerId))['content']
    categories = build_league_categories(candidate, context['league']['content'].get('stats', {}))
    if not categories:
        raise HTTPException(422, 'Comparable league metrics unavailable')
    result = league_fit_insights(db, LeagueFitInsightsIn(**payload.model_dump(), categories=categories), language, context=context)
    return {**result, 'league': context['league'], 'roles': context['roles'], 'shootingPerformanceBasis': 'coveredAverage'}


@router.post('/league-fit')
def league(payload: LeagueRequest, user_id: int = Depends(require_auth), db: Session = Depends(get_db), accept_language: str | None = Header(default=None)):
    def refresh_legacy_result(result):
        if result.get('shootingPerformanceBasis') == 'coveredAverage':
            return result
        return assess_league(db, payload, accept_language)

    return credited(
        db, user_id, 'league-fit', payload, lambda: assess_league(db, payload, accept_language),
        language=accept_language, complete_cached=refresh_legacy_result,
    )
