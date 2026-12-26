from enum import StrEnum


class AssetClass(StrEnum):
    AKTIE = "AKTIE"
    ETF = "ETF"
    KRYPTO = "KRYPTO"
    FOREX = "FOREX"
    INDEX = "INDEX"
    EDELMETALL = "EDELMETALL"
    ROHSTOFF = "ROHSTOFF"
    FONDS = "FONDS"


class Trust(StrEnum):
    """Vertrauensstufe einer Datenquelle. Nur BROKER und OFFIZIELL sind für Live-Entscheidungen zulässig."""

    BROKER = "BROKER"
    OFFIZIELL = "OFFIZIELL"  # dokumentierte API
    IMPORT = "IMPORT"  # vom Nutzer importierte Datei
    INOFFIZIELL = "INOFFIZIELL"


class Mode(StrEnum):
    A = "A"  # Absoluter Kapitalschutz
    B = "B"  # Kapitalschonender Live-Handel, jede Order einzeln freigegeben


class StrategyState(StrEnum):
    GESPERRT = "GESPERRT"  # noch nicht oder nicht bestanden
    PAPER = "PAPER"  # Backtest-Hürden bestanden, sammelt Paper-Nachweise
    LIVE_FAEHIG = "LIVE_FAEHIG"  # alle Hürden bestanden UND vom Nutzer bestätigt


class Venue(StrEnum):
    PAPER = "PAPER"
    LIVE = "LIVE"


NO_TRADE = "KEIN HANDEL – KAPITALSCHUTZ HAT PRIORITÄT."
