import { generateKeyPairSync, sign } from "node:crypto";
import { createServer } from "node:http";
import { json } from "node:stream/consumers";
import { AUTH_SERVICE } from "./api.ts";
import { PASSWORD } from "./handlers.ts";

// Stands in for Supabase Auth: it signs tokens with a key of its own, serves the
// public key for the backend to check them with, and answers the browser's
// cross-origin checks. A handler's refresh token is their email address.

const DASHBOARD = "http://localhost:5174";
const KEY_ID = "e2e";
const SECONDS = 3600;
const { privateKey, publicKey } = generateKeyPairSync("ec", {
  namedCurve: "P-256",
});

function encode(part: object) {
  return Buffer.from(JSON.stringify(part)).toString("base64url");
}

function session(email: string) {
  const expires = Math.floor(Date.now() / 1000) + SECONDS;
  const said = {
    iss: `${AUTH_SERVICE}/auth/v1`,
    aud: "authenticated",
    exp: expires,
    email,
  };
  const body = `${encode({ alg: "ES256", kid: KEY_ID })}.${encode(said)}`;
  const signature = sign("sha256", Buffer.from(body), {
    key: privateKey,
    dsaEncoding: "ieee-p1363",
  });
  return {
    access_token: `${body}.${signature.toString("base64url")}`,
    refresh_token: email,
    token_type: "bearer",
    expires_in: SECONDS,
    expires_at: expires,
    user: { id: email, email },
  };
}

interface Asked {
  email?: string;
  password?: string;
  refresh_token?: string;
}

function answer(path: string, asked: Asked): [number, object] {
  if (path.endsWith("/jwks.json")) {
    const key = { ...publicKey.export({ format: "jwk" }), kid: KEY_ID };
    return [200, { keys: [{ ...key, alg: "ES256", use: "sig" }] }];
  }
  if (!path.includes("/token")) return [200, {}];
  if (asked.refresh_token) return [200, session(asked.refresh_token)];
  if (asked.email && asked.password === PASSWORD)
    return [200, session(asked.email)];
  return [
    400,
    { error_code: "invalid_credentials", msg: "Invalid login credentials" },
  ];
}

createServer((request, response) => {
  const posted =
    request.method === "POST"
      ? json(request).catch(() => ({}))
      : Promise.resolve({});
  void posted.then((asked) => {
    const [status, body] =
      request.method === "OPTIONS"
        ? [200, {}]
        : answer(request.url ?? "", asked as Asked);
    response.writeHead(status, {
      "Content-Type": "application/json",
      "Access-Control-Allow-Origin": DASHBOARD,
      "Access-Control-Allow-Headers":
        request.headers["access-control-request-headers"] ?? "*",
      "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
    });
    response.end(JSON.stringify(body));
  });
}).listen(Number(new URL(AUTH_SERVICE).port), "127.0.0.1");
