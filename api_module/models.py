# api_module/models.py
from typing import Optional, Dict, Any, List, Literal
from pydantic import BaseModel, Field, EmailStr
from api_module.utilities import PlanLiteral
from api_module.report_access import rewarded_report_sections_enabled
from datetime import datetime

class ScoutingReportIn(BaseModel):
    sportmonksId: Optional[int] = Field(default=None, gt=0)
    sportmonksPlayerId: Optional[int] = Field(default=None, gt=0)
    sportmonks_player_id: Optional[int] = Field(default=None, gt=0)
    playerId: Optional[str] = None
    clubPlayerId: Optional[int] = None
    club_player_id: Optional[int] = None
    worldCupMode: Optional[bool] = False
    name: Optional[str] = None
    gender: Optional[str] = None
    nationality: Optional[str] = None
    team: Optional[str] = None
    league: Optional[str] = None
    age: Optional[float] = None
    height: Optional[float] = None
    weight: Optional[float] = None
    potential: Optional[int] = Field(default=None, ge=0, le=100)
    form: Optional[int] = Field(default=None, ge=0, le=100)
    tutorial_mode: Optional[bool] = False

class ScoutingReportOut(BaseModel):
    favorite_player_id: str
    status: Literal["ready", "processing", "failed"]
    content: Optional[str] = None
    content_json: Optional[Dict[str, Any]] = None
    language: Optional[str] = None
    version: int = 1
    rewarded_sections_enabled: bool = Field(default_factory=rewarded_report_sections_enabled)
    # NEW: echo the identity used for retrieval (helps debugging)
    player: Optional[ScoutingReportIn] = None

# ---- Favorite Players I/O ----
class FavoritePlayerIn(BaseModel):
    sportmonksId: Optional[int] = Field(default=None, gt=0)
    playerId: Optional[str] = None
    name: str
    nationality: Optional[str] = None
    age: Optional[int] = Field(default=None, ge=0)
    potential: Optional[int] = Field(default=None, ge=0, le=100)
    form: Optional[int] = Field(default=None, ge=0, le=100)
    gender: Optional[str] = None
    height: Optional[float] = Field(default=None, ge=0)
    weight: Optional[float] = Field(default=None, ge=0)
    team: Optional[str] = None
    league: Optional[str] = None
    worldCupMode: Optional[bool] = False
    formRevealed: Optional[bool] = False
    # Accepts SHORT or LONG; backend will normalize to LONG before storing.
    roles: List[str] = Field(default_factory=list)

class FavoritePlayerOut(BaseModel):
    performanceMetadata: Dict[str, Any] = Field(default_factory=dict)
    sportmonksId: Optional[int] = Field(default=None, gt=0)
    teamId: Optional[int] = Field(default=None, gt=0)
    leagueId: Optional[int] = Field(default=None, gt=0)
    contractTeamId: Optional[int] = Field(default=None, gt=0)
    id: str
    playerId: Optional[str] = None
    imageUrl: Optional[str] = None
    isOnLoan: Optional[bool] = None
    contractTeamName: Optional[str] = None
    loanEndDate: Optional[str] = None
    contractEndDate: Optional[str] = None
    endDate: Optional[str] = None
    name: str
    nationality: Optional[str] = None
    age: Optional[int] = None
    potential: Optional[int] = None
    form: Optional[int] = None
    gender: Optional[str] = None
    height: Optional[float] = None
    weight: Optional[float] = None
    team: Optional[str] = None
    league: Optional[str] = None
    # LONG strings (e.g., "Center Back")
    roles: List[str]

# ---- Auth & Profile models ----
class SignUpIn(BaseModel):
    referralCode: Optional[str] = Field(default=None, max_length=64)
    email: EmailStr
    password: str = Field(min_length=8)
    dob: str                    # YYYY-MM-DD
    country: str
    favorite_players: List[Dict[str, Any]] = []
    plan: Optional[str] = None  # default 'Free' if omitted
    newsletter: Optional[bool] = False

class LoginIn(BaseModel):
    email: EmailStr
    password: str
    uiLanguage: Optional[Literal["en", "tr"]] = None

class LoginOut(BaseModel):
    token: str
    user: Dict[str, Any]

class ProfileOut(BaseModel):
    id: int
    email: EmailStr
    dob: Optional[str] = None
    country: Optional[str] = None
    plan: str
    favorite_players: List[Any] = []
    uiLanguage: Optional[Literal["en", "tr"]] = None  

    subscriptionEndAt: Optional[datetime] = None
    subscriptionPlatform: Optional[str] = None
    subscriptionAutoRenew: Optional[bool] = None

    consent: bool = False
    tutorialCompleted: bool = False
    freeChatMessagesRemaining: int = 0

class ConsentPatch(BaseModel):
    consent: bool

class TutorialPatch(BaseModel):
    tutorialCompleted: bool = True

class ProfilePatch(BaseModel):
    dob: Optional[str] = None
    country: Optional[str] = None
    plan: Optional[str] = None
    favorite_players: Optional[List[Dict[str, Any]]] = None
    uiLanguage: Optional[Literal["en", "tr"]] = None
    consent: Optional[bool] = None

class PlanUpdateIn(BaseModel):
    plan: PlanLiteral

# Email
class ReachOutIn(BaseModel):
    message: str
class PasswordResetRequestIn(BaseModel):
  email: EmailStr

class VerifyResetIn(BaseModel):
  email: EmailStr
  code: str

class SignupCodeRequestIn(BaseModel):
  email: EmailStr

class VerifySignupIn(BaseModel):
  email: EmailStr
  code: str
  referralCode: Optional[str] = Field(default=None, max_length=64)
  uiLanguage: Literal["en", "tr"] | None = None

class SetNewPasswordIn(BaseModel):
    email: EmailStr
    new_password: str
    resetToken: Optional[str] = Field(default=None, max_length=128)
class IAPActivateIn(BaseModel):
    platform: Literal["ios", "android"]
    product_id: str
    external_id: str      # originalTransactionId (iOS) or purchaseToken (Android)
    receipt: Optional[str] = None

# ---- Chat models (existing) ----
class ChatIn(BaseModel):
    request_id: Optional[str] = Field(default=None, min_length=1, max_length=128)
    message: str
    session_id: Optional[str] = "default"
    strategy: Optional[str] = None
    tutorial_mode: Optional[bool] = False

class Query(BaseModel):
    question: str
    strategy: Optional[str] = None
    session_id: str  # required for session tracking


class PlayerPoolSearchIn(BaseModel):
    contractStatus: Optional[Literal["loan", "permanent"]] = None
    loanEndDate: Optional[str] = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    contractEndDate: Optional[str] = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    name: Optional[str] = None
    gender: Optional[Literal["male", "female"]] = None
    nationality: Optional[str] = None
    nationalityExact: Optional[bool] = False
    league: Optional[str] = None
    leagueExact: Optional[bool] = False
    team: Optional[str] = None
    teamExact: Optional[bool] = False
    minAge: Optional[float] = Field(default=None, ge=0)
    maxAge: Optional[float] = Field(default=None, ge=0)
    minHeight: Optional[float] = Field(default=None, ge=0)
    maxHeight: Optional[float] = Field(default=None, ge=0)
    minWeight: Optional[float] = Field(default=None, ge=0)
    maxWeight: Optional[float] = Field(default=None, ge=0)
    position: Optional[str] = None
    limit: Optional[int] = Field(default=100, ge=1, le=200)
    worldCupMode: Optional[bool] = False


class PlayerPoolSearchRow(BaseModel):
    id: str | int
    content: Dict[str, Any]


class PlayerPoolWeeklyPopularIn(BaseModel):
    limit: Optional[int] = Field(default=10, ge=1, le=10)
    worldCupMode: Optional[bool] = False


class PlayerPoolFilterOptionsOut(BaseModel):
    teamsByLeague: Dict[str, List[str]] = Field(default_factory=dict)
    teams: List[str]
    leagues: List[str]
    nationalities: List[str]
    positions: List[str]


class PlayerPoolPotentialOut(BaseModel):
    player_id: str
    status: Literal["ready"]
    potential: int = Field(ge=0, le=100)
    source: Literal["db", "model"]


class PlayerPoolFormOut(BaseModel):
    player_id: str
    status: Literal["ready"]
    form: int = Field(ge=0, le=100)
    source: Literal["db", "model"]


class MatchupComparisonIn(BaseModel):
    player1SportmonksId: Optional[int] = Field(default=None, gt=0)
    player2SportmonksId: Optional[int] = Field(default=None, gt=0)
    player1Id: str
    player2Id: str
    worldCupMode: Optional[bool] = False


class MatchupComparisonPlayer(BaseModel):
    id: str | int
    content: Dict[str, Any]


class MatchupComparisonOut(BaseModel):
    player1: MatchupComparisonPlayer
    player2: MatchupComparisonPlayer


class DailyScoutQuestionText(BaseModel):
    en: str
    tr: str


class DailyScoutChoice(BaseModel):
    id: str | int
    content: Dict[str, Any]


class DailyScoutAttemptOut(BaseModel):
    status: Literal["available", "skipped", "completed"]
    chosenPlayerId: Optional[str] = None
    isCorrect: Optional[bool] = None
    score: Optional[int] = None
    needsNickname: bool = False


class DailyScoutChallengeOut(BaseModel):
    challengeId: str
    challengeDate: str
    strategy: DailyScoutQuestionText
    question: DailyScoutQuestionText
    choices: List[DailyScoutChoice]
    winnerPlayerId: Optional[str] = None
    explanation: Optional[DailyScoutQuestionText] = None
    attempt: DailyScoutAttemptOut


class DailyScoutAnswerIn(BaseModel):
    challengeId: str
    chosenPlayerId: str
    # Older builds register after answering; opt in when the pre-answer form exists.
    requireNickname: bool = False


class DailyScoutNicknameIn(BaseModel):
    nickname: str = Field(min_length=2, max_length=24)


class DailyScoutNicknameOut(BaseModel):
    nickname: str


class DailyScoutLeaderboardRow(BaseModel):
    nickname: str | None
    rank: int = 0
    tier: str = "free"
    basePoints: int = 0
    bonusPoints: int = 0
    isYou: bool = False
    score: int
    played: int
    correct: int


class DailyScoutLeaderboardOut(BaseModel):
    weekStart: str
    rows: List[DailyScoutLeaderboardRow]
