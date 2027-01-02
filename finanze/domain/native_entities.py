from typing import Optional
from uuid import UUID

from domain.entity import (
    Entity,
    EntityOrigin,
    EntityType,
    Feature,
    TransactionKind,
)
from domain.external_integration import ExternalIntegrationId
from domain.global_position import ProductType
from domain.native_entity import (
    PinChannel,
    PinDetails,
    CredentialType,
    EntitySetupLoginType,
    EntitySessionCategory,
    InternalFeature,
    NativeFinancialEntity,
    NativeCryptoWalletEntity,
    NativeCryptoExchangeEntity,
)

MY_INVESTOR = NativeFinancialEntity(
    id=UUID("e0000000-0000-0000-0000-000000000001"),
    name="MyInvestor",
    natural_id="BACAESMM",
    type=EntityType.FINANCIAL_INSTITUTION,
    origin=EntityOrigin.NATIVE,
    features=[Feature.POSITION, Feature.AUTO_CONTRIBUTIONS, Feature.TRANSACTIONS],
    transaction_kinds=[TransactionKind.ACCOUNT, TransactionKind.INVESTMENT],
    products=[
        ProductType.ACCOUNT,
        ProductType.CARD,
        ProductType.STOCK_ETF,
        ProductType.FUND,
        ProductType.FUND_PORTFOLIO,
        ProductType.DEPOSIT,
        ProductType.CREDIT,
    ],
    setup_login_type=EntitySetupLoginType.AUTOMATED,
    session_category=EntitySessionCategory.UNDEFINED,
    pin=PinDetails(positions=6, channel=PinChannel.SMS),
    credentials_template={
        "user": CredentialType.ID,
        "password": CredentialType.PASSWORD,
    },
    icon_url=None,
    internal_features=[InternalFeature.TWO_FACTOR_OLD_TXS],
)

UNICAJA = NativeFinancialEntity(
    id=UUID("e0000000-0000-0000-0000-000000000002"),
    name="Unicaja",
    natural_id="UCJAES2M",
    type=EntityType.FINANCIAL_INSTITUTION,
    origin=EntityOrigin.NATIVE,
    features=[Feature.POSITION, Feature.AUTO_CONTRIBUTIONS, Feature.TRANSACTIONS],
    transaction_kinds=[TransactionKind.ACCOUNT],
    products=[ProductType.ACCOUNT, ProductType.CARD, ProductType.LOAN],
    setup_login_type=EntitySetupLoginType.MANUAL,
    session_category=EntitySessionCategory.UNDEFINED,
    credentials_template={
        "user": CredentialType.ID,
        "password": CredentialType.PASSWORD,
        "abck": CredentialType.INTERNAL,
    },
    icon_url=None,
    internal_features=[InternalFeature.TWO_FACTOR_OLD_TXS],
)

TRADE_REPUBLIC = NativeFinancialEntity(
    id=UUID("e0000000-0000-0000-0000-000000000003"),
    name="Trade Republic",
    natural_id="TRBKDEBB",
    type=EntityType.FINANCIAL_INSTITUTION,
    origin=EntityOrigin.NATIVE,
    features=[Feature.POSITION, Feature.TRANSACTIONS, Feature.AUTO_CONTRIBUTIONS],
    transaction_kinds=[TransactionKind.ACCOUNT, TransactionKind.INVESTMENT],
    products=[
        ProductType.ACCOUNT,
        ProductType.STOCK_ETF,
        ProductType.FUND,
        ProductType.CRYPTO,
    ],
    setup_login_type=EntitySetupLoginType.MANUAL,
    session_category=EntitySessionCategory.SHORT,
    pin=PinDetails(positions=4, channel=PinChannel.SMS),
    credentials_template={
        "phone": CredentialType.PHONE,
        "password": CredentialType.PIN,
        "awsWafToken": CredentialType.INTERNAL_TEMP,
    },
    icon_url=None,
)

URBANITAE = NativeFinancialEntity(
    id=UUID("e0000000-0000-0000-0000-000000000004"),
    name="Urbanitae",
    natural_id=None,
    type=EntityType.FINANCIAL_INSTITUTION,
    origin=EntityOrigin.NATIVE,
    features=[Feature.POSITION, Feature.TRANSACTIONS, Feature.HISTORIC],
    products=[ProductType.ACCOUNT, ProductType.REAL_ESTATE_CF],
    setup_login_type=EntitySetupLoginType.AUTOMATED,
    session_category=EntitySessionCategory.UNDEFINED,
    credentials_template={
        "user": CredentialType.EMAIL,
        "password": CredentialType.PASSWORD,
    },
    icon_url=None,
)

WECITY = NativeFinancialEntity(
    id=UUID("e0000000-0000-0000-0000-000000000005"),
    name="Wecity",
    natural_id=None,
    type=EntityType.FINANCIAL_INSTITUTION,
    origin=EntityOrigin.NATIVE,
    features=[Feature.POSITION, Feature.TRANSACTIONS, Feature.HISTORIC],
    products=[ProductType.ACCOUNT, ProductType.REAL_ESTATE_CF],
    setup_login_type=EntitySetupLoginType.AUTOMATED,
    session_category=EntitySessionCategory.MEDIUM,
    pin=PinDetails(positions=6, channel=PinChannel.SMS),
    credentials_template={
        "user": CredentialType.EMAIL,
        "password": CredentialType.PASSWORD,
    },
    icon_url=None,
)

SEGO = NativeFinancialEntity(
    id=UUID("e0000000-0000-0000-0000-000000000006"),
    name="SEGO",
    natural_id=None,
    type=EntityType.FINANCIAL_INSTITUTION,
    origin=EntityOrigin.NATIVE,
    features=[Feature.POSITION, Feature.TRANSACTIONS, Feature.HISTORIC],
    products=[
        ProductType.ACCOUNT,
        ProductType.FACTORING,
        ProductType.REAL_ESTATE_CF,
        ProductType.ALTERNATIVE,
    ],
    setup_login_type=EntitySetupLoginType.AUTOMATED,
    session_category=EntitySessionCategory.MEDIUM,
    pin=PinDetails(positions=6, channel=PinChannel.EMAIL),
    credentials_template={
        "user": CredentialType.EMAIL,
        "password": CredentialType.PASSWORD,
    },
    icon_url=None,
)

MINTOS = NativeFinancialEntity(
    id=UUID("e0000000-0000-0000-0000-000000000007"),
    name="Mintos",
    natural_id=None,
    type=EntityType.FINANCIAL_INSTITUTION,
    origin=EntityOrigin.NATIVE,
    features=[Feature.POSITION, Feature.TRANSACTIONS],
    products=[ProductType.ACCOUNT, ProductType.CROWDLENDING, ProductType.STOCK_ETF],
    setup_login_type=EntitySetupLoginType.MANUAL,
    session_category=EntitySessionCategory.NONE,
    credentials_template={
        "user": CredentialType.EMAIL,
        "password": CredentialType.PASSWORD,
        "cookie": CredentialType.INTERNAL_TEMP,
    },
    icon_url=None,
)

F24 = NativeFinancialEntity(
    id=UUID("e0000000-0000-0000-0000-000000000008"),
    name="Freedom24",
    natural_id=None,
    type=EntityType.FINANCIAL_INSTITUTION,
    origin=EntityOrigin.NATIVE,
    features=[Feature.POSITION, Feature.TRANSACTIONS],
    transaction_kinds=[TransactionKind.ACCOUNT, TransactionKind.INVESTMENT],
    products=[ProductType.ACCOUNT, ProductType.DEPOSIT, ProductType.STOCK_ETF],
    setup_login_type=EntitySetupLoginType.AUTOMATED,
    session_category=EntitySessionCategory.UNDEFINED,
    credentials_template={
        "user": CredentialType.EMAIL,
        "password": CredentialType.PASSWORD,
    },
    icon_url=None,
)

INDEXA_CAPITAL = NativeFinancialEntity(
    id=UUID("e0000000-0000-0000-0000-000000000009"),
    name="Indexa Capital",
    natural_id=None,
    type=EntityType.FINANCIAL_INSTITUTION,
    origin=EntityOrigin.NATIVE,
    features=[Feature.POSITION, Feature.TRANSACTIONS],
    products=[ProductType.ACCOUNT, ProductType.FUND, ProductType.FUND_PORTFOLIO],
    setup_login_type=EntitySetupLoginType.AUTOMATED,
    session_category=EntitySessionCategory.UNDEFINED,
    credentials_template={"token": CredentialType.API_TOKEN},
    icon_url=None,
)

ING = NativeFinancialEntity(
    id=UUID("e0000000-0000-0000-0000-000000000010"),
    name="ING",
    natural_id="INGDESMM",
    type=EntityType.FINANCIAL_INSTITUTION,
    origin=EntityOrigin.NATIVE,
    features=[Feature.POSITION, Feature.TRANSACTIONS, Feature.AUTO_CONTRIBUTIONS],
    transaction_kinds=[TransactionKind.ACCOUNT, TransactionKind.INVESTMENT],
    products=[
        ProductType.ACCOUNT,
        ProductType.CARD,
        ProductType.STOCK_ETF,
        ProductType.FUND,
    ],
    setup_login_type=EntitySetupLoginType.MANUAL,
    session_category=EntitySessionCategory.NONE,
    credentials_template={
        "genomaCookie": CredentialType.INTERNAL_TEMP,
        "genomaSessionId": CredentialType.INTERNAL_TEMP,
        "apiCookie": CredentialType.INTERNAL_TEMP,
        "apiAuth": CredentialType.INTERNAL_TEMP,
        "apiExtendedSessionCtx": CredentialType.INTERNAL_TEMP,
        "genomaLoginCookie": CredentialType.INTERNAL_TEMP,
    },
    icon_url=None,
    internal_features=[InternalFeature.TWO_FACTOR_OLD_TXS],
)

CAJAMAR = NativeFinancialEntity(
    id=UUID("e0000000-0000-0000-0000-000000000011"),
    name="Grupo Cajamar",
    natural_id="BCCAESMM",
    type=EntityType.FINANCIAL_INSTITUTION,
    origin=EntityOrigin.NATIVE,
    features=[Feature.POSITION, Feature.TRANSACTIONS],
    transaction_kinds=[TransactionKind.ACCOUNT],
    products=[
        ProductType.ACCOUNT,
        ProductType.CARD,
        ProductType.LOAN,
        ProductType.CREDIT,
    ],
    setup_login_type=EntitySetupLoginType.AUTOMATED,
    session_category=EntitySessionCategory.UNDEFINED,
    credentials_template={
        "user": CredentialType.USER,
        "password": CredentialType.PASSWORD,
    },
    icon_url=None,
    internal_features=[InternalFeature.TWO_FACTOR_OLD_TXS],
)

DEGIRO = NativeFinancialEntity(
    id=UUID("e0000000-0000-0000-0000-000000000012"),
    name="DEGIRO",
    natural_id=None,
    type=EntityType.FINANCIAL_INSTITUTION,
    origin=EntityOrigin.NATIVE,
    features=[Feature.POSITION, Feature.TRANSACTIONS],
    products=[
        ProductType.ACCOUNT,
        ProductType.STOCK_ETF,
        ProductType.FUND,
    ],
    setup_login_type=EntitySetupLoginType.AUTOMATED,
    session_category=EntitySessionCategory.MEDIUM,
    credentials_template={
        "user": CredentialType.USER,
        "password": CredentialType.PASSWORD,
    },
    icon_url=None,
    internal_features=[InternalFeature.REMEMBER_DEVICE],
)

IBKR = NativeFinancialEntity(
    id=UUID("e0000000-0000-0000-0000-000000000013"),
    name="Interactive Brokers",
    natural_id=None,
    type=EntityType.FINANCIAL_INSTITUTION,
    origin=EntityOrigin.NATIVE,
    features=[Feature.POSITION, Feature.TRANSACTIONS],
    products=[
        ProductType.ACCOUNT,
        ProductType.STOCK_ETF,
    ],
    setup_login_type=EntitySetupLoginType.MANUAL,
    session_category=EntitySessionCategory.NONE,
    credentials_template={
        "user": CredentialType.USER,
        "password": CredentialType.PASSWORD,
        "cookie": CredentialType.INTERNAL_TEMP,
    },
    icon_url=None,
)

B100 = NativeFinancialEntity(
    id=UUID("e0000000-0000-0000-0000-000000000014"),
    name="B100",
    natural_id="CAGLESMM100",
    type=EntityType.FINANCIAL_INSTITUTION,
    origin=EntityOrigin.NATIVE,
    features=[Feature.POSITION, Feature.TRANSACTIONS],
    transaction_kinds=[TransactionKind.ACCOUNT],
    products=[ProductType.ACCOUNT, ProductType.CARD],
    setup_login_type=EntitySetupLoginType.AUTOMATED,
    session_category=EntitySessionCategory.UNDEFINED,
    pin=PinDetails(positions=6, channel=PinChannel.SMS),
    credentials_template={
        "user": CredentialType.ID,
        "password": CredentialType.PIN,
    },
    icon_url=None,
)

CRESCENTA = NativeFinancialEntity(
    id=UUID("e0000000-0000-0000-0000-000000000015"),
    name="Crescenta",
    natural_id=None,
    type=EntityType.FINANCIAL_INSTITUTION,
    origin=EntityOrigin.NATIVE,
    features=[Feature.POSITION, Feature.TRANSACTIONS],
    products=[ProductType.FUND],
    setup_login_type=EntitySetupLoginType.AUTOMATED,
    session_category=EntitySessionCategory.UNDEFINED,
    credentials_template={
        "user": CredentialType.EMAIL,
        "password": CredentialType.PASSWORD,
    },
    icon_url=None,
)

TRADING212 = NativeFinancialEntity(
    id=UUID("e0000000-0000-0000-0000-000000000016"),
    name="Trading 212",
    natural_id=None,
    type=EntityType.FINANCIAL_INSTITUTION,
    origin=EntityOrigin.NATIVE,
    features=[Feature.POSITION, Feature.TRANSACTIONS],
    products=[
        ProductType.ACCOUNT,
        ProductType.STOCK_ETF,
    ],
    setup_login_type=EntitySetupLoginType.AUTOMATED,
    session_category=EntitySessionCategory.UNDEFINED,
    credentials_template={
        "apiKey": CredentialType.API_TOKEN,
        "secretKey": CredentialType.API_TOKEN,
    },
    icon_url=None,
)


def _create_crypto_entity(
    num: int,
    name: str,
    features: list[Feature] = [Feature.POSITION],
    required_external_integrations: list[ExternalIntegrationId] = [],
    allows_hd_wallet: bool = False,
) -> NativeCryptoWalletEntity:
    return NativeCryptoWalletEntity(
        id=UUID(f"c0000000-0000-0000-0000-000000000{num:03d}"),
        name=name,
        natural_id=None,
        type=EntityType.CRYPTO_WALLET,
        origin=EntityOrigin.NATIVE,
        features=features,
        required_external_integrations=required_external_integrations,
        icon_url=None,
        allows_hd_wallet=allows_hd_wallet,
    )


BITCOIN = _create_crypto_entity(1, "Bitcoin", allows_hd_wallet=True)
ETHEREUM = _create_crypto_entity(2, "Ethereum")
LITECOIN = _create_crypto_entity(3, "Litecoin", allows_hd_wallet=True)
TRON = _create_crypto_entity(4, "Tron")
BSC = _create_crypto_entity(
    5,
    "Binance Smart Chain",
)
ZERION = _create_crypto_entity(
    6, "Zerion", required_external_integrations=[ExternalIntegrationId.ZERION]
)
BTB_FINANCE = _create_crypto_entity(
    7,
    "BTB Finance",
    required_external_integrations=[ExternalIntegrationId.BTB_FINANCE],
)

BINANCE = NativeCryptoExchangeEntity(
    id=UUID("ce000000-0000-0000-0000-000000000001"),
    name="Binance",
    natural_id=None,
    type=EntityType.CRYPTO_EXCHANGE,
    origin=EntityOrigin.NATIVE,
    features=[Feature.POSITION, Feature.TRANSACTIONS],
    products=[ProductType.CRYPTO, ProductType.DERIVATIVE],
    setup_login_type=EntitySetupLoginType.AUTOMATED,
    session_category=EntitySessionCategory.UNDEFINED,
    credentials_template={
        "apiKey": CredentialType.API_TOKEN,
        "secretKey": CredentialType.API_TOKEN,
    },
    icon_url=None,
)

KRAKEN = NativeCryptoExchangeEntity(
    id=UUID("ce000000-0000-0000-0000-000000000002"),
    name="Kraken",
    natural_id=None,
    type=EntityType.CRYPTO_EXCHANGE,
    origin=EntityOrigin.NATIVE,
    features=[Feature.POSITION, Feature.TRANSACTIONS],
    transaction_kinds=[TransactionKind.ACCOUNT, TransactionKind.INVESTMENT],
    products=[ProductType.CRYPTO, ProductType.ACCOUNT],
    setup_login_type=EntitySetupLoginType.AUTOMATED,
    session_category=EntitySessionCategory.UNDEFINED,
    credentials_template={
        "apiKey": CredentialType.API_TOKEN,
        "secretKey": CredentialType.API_TOKEN,
    },
    icon_url=None,
)

POLYMARKET = NativeFinancialEntity(
    id=UUID("fe000000-0000-0000-0000-000000000001"),
    name="Polymarket",
    natural_id=None,
    type=EntityType.MARKET_FORECAST_PLATFORM,
    origin=EntityOrigin.NATIVE,
    features=[Feature.POSITION, Feature.TRANSACTIONS],
    products=[ProductType.ACCOUNT, ProductType.MARKET_FORECAST],
    setup_login_type=EntitySetupLoginType.AUTOMATED,
    session_category=EntitySessionCategory.UNDEFINED,
    credentials_template={
        "identifier": CredentialType.USER,
    },
    icon_url=None,
)

COMMODITIES = Entity(
    id=UUID("ccccdddd-0000-0000-0000-000000000000"),
    name="Commodity Source",
    natural_id=None,
    type=EntityType.COMMODITY,
    origin=EntityOrigin.INTERNAL,
    icon_url=None,
)

NATIVE_ENTITIES = [
    MY_INVESTOR,
    UNICAJA,
    TRADE_REPUBLIC,
    URBANITAE,
    WECITY,
    SEGO,
    MINTOS,
    F24,
    INDEXA_CAPITAL,
    ING,
    CAJAMAR,
    DEGIRO,
    IBKR,
    B100,
    CRESCENTA,
    TRADING212,
    BITCOIN,
    ETHEREUM,
    LITECOIN,
    TRON,
    BSC,
    ZERION,
    BTB_FINANCE,
    BINANCE,
    KRAKEN,
    POLYMARKET,
    COMMODITIES,
]


def get_native_by_id(
    entity_id: UUID, *entity_types: EntityType
) -> Optional[NativeFinancialEntity | NativeCryptoWalletEntity]:
    return next(
        (e for e in NATIVE_ENTITIES if entity_id == e.id and e.type in entity_types),
        None,
    )
