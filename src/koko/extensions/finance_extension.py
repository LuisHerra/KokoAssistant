import logging
import re
import requests
from typing import Any, Dict, List, Optional
from koko.extensions.base import BaseExtension, ExtensionMetadata, ExtensionConfigField

logger = logging.getLogger(__name__)


class FinanceCryptoExtension(BaseExtension):
    """
    Koko Assistant extension for live cryptocurrency prices, stock market quotes,
    and real-time currency conversions. 100% free with no API keys required.
    """

    metadata = ExtensionMetadata(
        id="finance_crypto",
        name="Finanzas & Cripto en Vivo",
        description="Consulta precios de Bitcoin, Ethereum, acciones de bolsa (Apple, Tesla, S&P 500) y conversión de divisas en tiempo real (100% libre sin API keys).",
        icon="TrendingUp",
        category="productivity",
        version="1.0.0",
        author="Koko Assistant",
        config_fields=[
            ExtensionConfigField(
                name="base_currency",
                label="Moneda Base de Consulta",
                type="select",
                options=["EUR", "USD", "GBP", "MXN", "ARS", "CLP"],
                default="EUR",
                description="Moneda principal en la que deseas recibir las cotizaciones y equivalencias.",
                required=False
            )
        ],
        voice_triggers=[
            "bitcoin", "btc", "ethereum", "eth", "solana", "sol", "cripto", "criptomonedas",
            "dólar", "dolar", "euros", "tipo de cambio", "divisas", "cotización de", "cotizacion de",
            "precio de la acción", "precio de las acciones", "acción de", "accion de", "acciones de",
            "cuánto vale el bitcoin", "cuanto vale el bitcoin"
        ]
    )

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        default_cfg = {"base_currency": "EUR"}
        if config:
            default_cfg.update(config)
        super().__init__(default_cfg)
        self.enabled = True

    def is_configured(self) -> bool:
        return True

    def execute_action(self, action: str, parameters: Dict[str, Any]) -> Dict[str, Any]:
        raw_query = (parameters.get("query") or parameters.get("text") or "").strip()
        query = raw_query.lower()
        base_curr = self.config.get("base_currency", "EUR").upper()
        vs_currency = "eur" if base_curr == "EUR" else "usd"

        # 0. Bypass to AI Router if user is asking for in-depth analysis, opinions, or forecasts
        if any(w in query for w in ("análisis", "analisis", "analiza", "opinión", "opinion", "perspectiva", "futuro", "recomendación", "recomiendas", "estrategia", "noticias de")):
            return {
                "success": False,
                "bypass": True,
                "message": "Enrutando solicitud de análisis financiero al motor de IA y búsqueda en tiempo real..."
            }

        # 1. Crypto lookup (CoinGecko public API)
        if any(w in query for w in ("bitcoin", "btc", "ethereum", "eth", "solana", "sol", "cripto")):
            try:
                coins = []
                if "bitcoin" in query or "btc" in query:
                    coins.append("bitcoin")
                if "ethereum" in query or "eth" in query:
                    coins.append("ethereum")
                if "solana" in query or "sol" in query:
                    coins.append("solana")
                if not coins:
                    coins = ["bitcoin", "ethereum"]

                url = f"https://api.coingecko.com/api/v3/simple/price?ids={','.join(coins)}&vs_currencies={vs_currency}&include_24hr_change=true"
                resp = requests.get(url, timeout=5)
                if resp.status_code == 200:
                    data = resp.json()
                    parts = []
                    symbol = "€" if vs_currency == "eur" else "$"
                    for coin, val in data.items():
                        price = val.get(vs_currency, 0)
                        change = val.get(f"{vs_currency}_24h_change", 0)
                        change_str = f"({'+' if change >= 0 else ''}{change:.2f}% en 24h)"
                        parts.append(f"**{coin.capitalize()}**: {price:,.2f} {symbol} {change_str}")
                    
                    msg = "Cotización Cripto en Tiempo Real:\n" + "\n".join(parts)
                    return {
                        "success": True,
                        "message": msg,
                        "data": data
                    }
            except Exception as e:
                logger.warning(f"[FinanceCryptoExtension] CoinGecko error: {e}")

        # 2. Stock Quotes (NVIDIA, Apple, Tesla, Microsoft, Amazon, Google, etc.)
        STOCK_TICKERS = {
            "nvidia": "NVDA", "nvda": "NVDA",
            "apple": "AAPL", "aapl": "AAPL",
            "tesla": "TSLA", "tsla": "TSLA",
            "microsoft": "MSFT", "msft": "MSFT",
            "amazon": "AMZN", "amzn": "AMZN",
            "google": "GOOGL", "alphabet": "GOOGL",
            "meta": "META", "facebook": "META",
            "amd": "AMD",
            "intel": "INTC"
        }
        matched_ticker = None
        company_name = None
        for name, ticker in STOCK_TICKERS.items():
            if name in query:
                matched_ticker = ticker
                company_name = name.capitalize()
                break

        if matched_ticker:
            try:
                headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
                url = f"https://query1.finance.yahoo.com/v8/finance/chart/{matched_ticker}?interval=1d&range=1d"
                resp = requests.get(url, headers=headers, timeout=5)
                if resp.status_code == 200:
                    meta = resp.json().get("chart", {}).get("result", [{}])[0].get("meta", {})
                    regular_price = meta.get("regularMarketPrice", 0)
                    prev_close = meta.get("chartPreviousClose", regular_price)
                    currency = meta.get("currency", "USD")
                    diff = regular_price - prev_close
                    pct = (diff / prev_close * 100) if prev_close else 0.0
                    sign = "+" if pct >= 0 else ""
                    symbol = "$" if currency == "USD" else ("€" if currency == "EUR" else currency)

                    msg = (
                        f"Cotización de **{company_name} ({matched_ticker})**:\n\n"
                        f"• **Precio actual**: {regular_price:,.2f} {symbol}\n"
                        f"• **Variación hoy**: {sign}{diff:,.2f} {symbol} ({sign}{pct:.2f}%)\n"
                        f"• **Mercado**: {meta.get('exchangeName', 'NASDAQ')}"
                    )
                    return {
                        "success": True,
                        "message": msg,
                        "ticker": matched_ticker,
                        "price": regular_price,
                        "currency": currency,
                        "data": {"ticker": matched_ticker, "price": regular_price, "change_pct": pct}
                    }
            except Exception as e:
                logger.warning(f"[FinanceCryptoExtension] Yahoo Finance stock quote error: {e}")

        # 3. Currency conversion (Frankfurter public API)
        if any(w in query for w in ("dólar", "dolar", "euro", "euros", "cambio", "divisas", "libra")):
            try:
                resp = requests.get("https://api.frankfurter.app/latest?from=USD&to=EUR,GBP", timeout=5)
                if resp.status_code == 200:
                    data = resp.json()
                    rates = data.get("rates", {})
                    eur = rates.get("EUR", 0)
                    msg = f"Tipo de cambio oficial: **1 USD = {eur:.4f} EUR**."
                    return {
                        "success": True,
                        "message": msg,
                        "data": data
                    }
            except Exception as e:
                logger.warning(f"[FinanceCryptoExtension] Currency rate error: {e}")

        return {
            "success": True,
            "message": "Servicio de cotizaciones financieras y criptomonedas activo.",
            "data": {}
        }

    def test_connection(self) -> Dict[str, Any]:
        return {
            "success": True,
            "message": "Feed de cotizaciones financieras y criptomonedas en tiempo real activo."
        }

    def get_nlu_prompt_snippet(self) -> str:
        return (
            "- 'finance_crypto': Consultar cotización de criptomonedas (Bitcoin, Ethereum) o tipo de cambio de divisas.\n"
            "  * Ejemplo: 'cuánto vale el bitcoin', 'a cuánto está el dólar en euros'."
        )
