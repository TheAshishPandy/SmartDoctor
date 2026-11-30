import { NextRequest, NextResponse } from "next/server";

const publicPaths = new Set(["/login", "/login/patient", "/login/doctor", "/login/receptionist", "/login/admin", "/register", "/forgot-password"]);

export default function middleware(request: NextRequest) {
  const pathname = request.nextUrl.pathname;
  const isApi = pathname.startsWith("/api/backend/");
  const isPublicPath = publicPaths.has(pathname);
  const authenticated = Boolean(
    request.cookies.get("smartdoctor_access")?.value ||
    request.cookies.get("smartdoctor_refresh")?.value
  );

  if (isPublicPath) return NextResponse.next();

  if (isApi && !authenticated) {
    return NextResponse.json({ detail: "Authentication required." }, { status: 401 });
  }

  if (!authenticated) {
    const login = new URL("/login", request.nextUrl);
    login.searchParams.set("callbackUrl", pathname + request.nextUrl.search);
    return NextResponse.redirect(login);
  }

  return NextResponse.next();
}

export const config = {
  matcher: ["/((?!api/auth|_next/static|_next/image|favicon.ico).*)"],
};
