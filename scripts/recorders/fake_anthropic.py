import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LOG = open(sys.argv[2], "a")
PLAN = [
    ("lookup_order", {"order_id": "A-1042"}),
    ("check_refund_policy", {"order_id": "A-1042", "reason": "damaged"}),
    ("issue_refund", {"order_id": "A-1042", "amount": 59.0}),
]
FINAL = "Your refund R-77 of $59.00 for order A-1042 has been issued."


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        LOG.write(f"GET {self.path}\n")
        LOG.flush()
        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])) or b"{}")
        LOG.write(f"POST {self.path} tools={[t.get('name') for t in body.get('tools', [])][:50]}\n")
        LOG.flush()
        if "count_tokens" in self.path:
            return self._json({"input_tokens": 100})
        msgs = body.get("messages", [])
        names = {t.get("name") for t in body.get("tools", [])}
        done = sum(
            1
            for m in msgs
            if m["role"] == "user"
            and isinstance(m["content"], list)
            and any(b.get("type") == "tool_result" for b in m["content"])
        )
        if not any(n and n.endswith("lookup_order") for n in names):
            content = [{"type": "text", "text": "ok"}]
            stop = "end_turn"
        elif done < len(PLAN):
            name, args = PLAN[done]
            full = next(n for n in names if n.endswith(name))
            content = [
                {"type": "tool_use", "id": f"toolu_{done + 1:02d}", "name": full, "input": args}
            ]
            stop = "tool_use"
        else:
            content = [{"type": "text", "text": FINAL}]
            stop = "end_turn"
        usage = {
            "input_tokens": 400,
            "output_tokens": 40,
            "cache_read_input_tokens": 256,
            "cache_creation_input_tokens": 0,
        }
        msg = {
            "id": f"msg_{done}",
            "type": "message",
            "role": "assistant",
            "model": body.get("model"),
            "content": content,
            "stop_reason": stop,
            "stop_sequence": None,
            "usage": usage,
        }
        if not body.get("stream"):
            return self._json(msg)
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.end_headers()

        def ev(t, d):
            self.wfile.write(f"event: {t}\ndata: {json.dumps(d)}\n\n".encode())

        ev(
            "message_start",
            {
                "type": "message_start",
                "message": {
                    **msg,
                    "content": [],
                    "stop_reason": None,
                    "usage": {**usage, "output_tokens": 1},
                },
            },
        )
        for i, b in enumerate(content):
            if b["type"] == "text":
                ev(
                    "content_block_start",
                    {
                        "type": "content_block_start",
                        "index": i,
                        "content_block": {"type": "text", "text": ""},
                    },
                )
                ev(
                    "content_block_delta",
                    {
                        "type": "content_block_delta",
                        "index": i,
                        "delta": {"type": "text_delta", "text": b["text"]},
                    },
                )
            else:
                ev(
                    "content_block_start",
                    {
                        "type": "content_block_start",
                        "index": i,
                        "content_block": {**b, "input": {}},
                    },
                )
                ev(
                    "content_block_delta",
                    {
                        "type": "content_block_delta",
                        "index": i,
                        "delta": {
                            "type": "input_json_delta",
                            "partial_json": json.dumps(b["input"]),
                        },
                    },
                )
            ev("content_block_stop", {"type": "content_block_stop", "index": i})
        ev(
            "message_delta",
            {
                "type": "message_delta",
                "delta": {"stop_reason": stop, "stop_sequence": None},
                "usage": {"output_tokens": 40},
            },
        )
        ev("message_stop", {"type": "message_stop"})

    def _json(self, d):
        b = json.dumps(d).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
