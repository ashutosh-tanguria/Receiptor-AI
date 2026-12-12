import { NextResponse, type NextRequest } from "next/server";

export function POST(request: NextRequest) {
  return NextResponse.redirect(new URL("/#capture=unavailable", request.url), {status: 303});
}
