"""Thin CoinGecko API client. Returns (data, endpoint) so every figure can be sourced."""
import time
from collections import namedtuple

import requests

from .config import CG_BASE, CG_KEY, NETWORK

Result = namedtuple("Result", "data endpoint")


class CGError(Exception):
    pass


class CG:
    def __init__(self, key=None, base=None, session=None):
        self.key = key or CG_KEY
        self.base = base or CG_BASE
        self.s = session or requests.Session()

    def _get(self, path, params=None):
        if not self.key:
            raise CGError("CG_KEY is missing. Add it to your .env file.")
        last = None
        for attempt in range(3):
            try:
                r = self.s.get(
                    f"{self.base}{path}",
                    headers={"x-cg-pro-api-key": self.key},
                    params=params,
                    timeout=20,
                )
            except requests.RequestException as e:
                last = str(e)
                time.sleep(1.5 * (attempt + 1))
                continue
            if r.status_code == 200:
                return Result(r.json(), path)
            if r.status_code in (429, 500, 502, 503, 504):
                last = f"HTTP {r.status_code}"
                time.sleep(2 * (attempt + 1))
                continue
            raise CGError(f"HTTP {r.status_code} for {path}")
        raise CGError(f"CoinGecko did not answer for {path}: {last}")

    def simple_price(self, coin_ids, vs="usd,ngn"):
        return self._get("/simple/price", {"ids": coin_ids, "vs_currencies": vs})

    def onchain_price(self, address, network=NETWORK):
        return self._get(f"/onchain/simple/networks/{network}/token_price/{address}")

    def token_pools(self, address, network=NETWORK):
        return self._get(f"/onchain/networks/{network}/tokens/{address}/pools")

    def token_info(self, address, network=NETWORK):
        return self._get(f"/onchain/networks/{network}/tokens/{address}/info")

    def wallet_balances(self, wallet, network=NETWORK):
        return self._get(f"/onchain/wallets/{wallet}/balances", {"networks": network})
