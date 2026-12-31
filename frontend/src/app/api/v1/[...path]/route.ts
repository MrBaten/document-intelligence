import http from "node:http";
import https from "node:https";
import { Readable } from "node:stream";
import type { ReadableStream as NodeReadableStream } from "node:stream/web";
import type { NextRequest } from "next/server";

export const dynamic = "force-dynamic";

const HOP_BY_HOP = new Set([
  "connection",
  "expect",
  "host",
  "keep-alive",
  "proxy-authenticate",
  "proxy-authorization",
  "te",
  "trailer",
  "transfer-encoding",
  "upgrade",
]);
const WITHOUT_BODY = new Set([204, 205, 304]);

function requestHeaders(request: NextRequest): http.OutgoingHttpHeaders {
  const headers: http.OutgoingHttpHeaders = {};
  request.headers.forEach((value, name) => {
    if (!HOP_BY_HOP.has(name)) headers[name] = value;
  });
  return headers;
}

function toResponse(upstream: http.IncomingMessage, method: string): Response {
  const headers = new Headers();
  for (const [name, values] of Object.entries(upstream.headersDistinct)) {
    if (HOP_BY_HOP.has(name)) continue;
    for (const value of values ?? []) headers.append(name, value);
  }
  const status = upstream.statusCode ?? 502;
  if (method === "HEAD" || WITHOUT_BODY.has(status)) {
    upstream.resume();
    return new Response(null, { status, headers });
  }
  return new Response(Readable.toWeb(upstream) as ReadableStream<Uint8Array>, { status, headers });
}

/**
 * Streams the request to the API and its answer back. node:http is used instead of fetch because
 * it keeps the original Content-Length and can answer before a large upload has been fully sent.
 */
function forward(request: NextRequest): Promise<Response> {
  const base = process.env.API_URL ?? "http://localhost:8080";
  const target = new URL(request.nextUrl.pathname + request.nextUrl.search, base);
  const client = target.protocol === "https:" ? https : http;

  return new Promise((resolve) => {
    const upstream = client.request(target, {
      method: request.method,
      headers: requestHeaders(request),
    });
    const body = request.body
      ? Readable.fromWeb(request.body as NodeReadableStream<Uint8Array>)
      : null;

    upstream.on("response", (answer) => {
      if (body && !body.readableEnded) {
        // The API answered early. Let the browser finish sending so that it reads the answer.
        body.unpipe(upstream);
        body.resume();
      }
      resolve(toResponse(answer, request.method));
    });
    upstream.on("error", (error) => {
      body?.resume();
      if (!request.signal.aborted) console.error(`API request failed: ${error.message}`);
      resolve(Response.json({ detail: "The server is not reachable." }, { status: 502 }));
    });
    request.signal.addEventListener("abort", () => upstream.destroy(), { once: true });

    if (body) {
      body.on("error", () => upstream.destroy());
      body.pipe(upstream);
    } else {
      upstream.end();
    }
  });
}

export {
  forward as DELETE,
  forward as GET,
  forward as HEAD,
  forward as PATCH,
  forward as POST,
  forward as PUT,
};
