#!/usr/bin/env python3
"""Minimal /api/decide for the Maestro catalog-project fine-tune (PyTorch).

ollaya ONNX does not match this checkpoint. Maestro SSHs to amvara8 and
curls http://127.0.0.1:11437/api/decide for catalog_project only.
"""
from __future__ import annotations

import json
import logging
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import laya

HOST = "127.0.0.1"
PORT = 11437
CKPT = Path("/root/laya-catalog-train/out/catalog-project-multilingual-v4")
MODEL_NAME = "laya:catalog-project-multilingual"

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
log = logging.getLogger("catalog-decide")

log.info("loading %s", CKPT)
AGENT = laya.load(str(CKPT))
DEFAULT_Q = json.loads((CKPT / "questions.json").read_text())
log.info("ready on %s:%s", HOST, PORT)


def _choice_from_answer(ans) -> tuple[str, float, dict]:
    if isinstance(ans, dict):
        probs = ans.get("probabilities") or {}
        label = ans.get("label") or ans.get("choice")
        if not label and probs:
            label = max(probs, key=probs.get)
        conf = float(probs.get(label, ans.get("confidence") or 0.0)) if label else 0.0
        return str(label or ""), conf, {str(k): float(v) for k, v in probs.items()}
    return str(ans), 0.0, {}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        log.info("%s - " + fmt, self.address_string(), *args)

    def _send(self, code: int, payload: dict) -> None:
        raw = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        if self.path.rstrip("/") in {"", "/api/version", "/api/tags"}:
            self._send(
                200,
                {
                    "model": MODEL_NAME,
                    "backend": "pytorch-laya",
                    "checkpoint": str(CKPT),
                },
            )
            return
        self._send(404, {"error": "not found"})

    def do_POST(self) -> None:
        if self.path.rstrip("/") != "/api/decide":
            self._send(404, {"error": "not found"})
            return
        length = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(length).decode() or "{}")
        except json.JSONDecodeError:
            self._send(400, {"error": "invalid json"})
            return
        state = body.get("state")
        questions = body.get("questions") or DEFAULT_Q
        if not isinstance(state, str) or not isinstance(questions, dict) or not questions:
            self._send(400, {"error": "state and questions required"})
            return
        try:
            pred = AGENT.predict(state, questions)
        except Exception as e:
            log.exception("predict failed")
            self._send(500, {"error": str(e)})
            return
        answers_out = {}
        raw_answers = pred.get("answers") if isinstance(pred, dict) else {}
        for qid in questions:
            label, conf, probs = _choice_from_answer((raw_answers or {}).get(qid))
            answers_out[qid] = {
                "choice": label,
                "confidence": conf,
                "probabilities": probs,
            }
        self._send(
            200,
            {
                "model": MODEL_NAME,
                "answers": answers_out,
            },
        )


if __name__ == "__main__":
    httpd = ThreadingHTTPServer((HOST, PORT), Handler)
    httpd.serve_forever()
