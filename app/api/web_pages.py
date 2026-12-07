"""Serve the compiled React app only at its explicit page routes."""
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.api.deps import get_session_service
from app.api.web_auth import COOKIE_NAME, is_operator
from app.application.auth_sessions import AttemptUnauthorized, SessionService


def register_web_pages(app: FastAPI, directory: Path) -> None:
    def page(status_code: int = 200):
        index = directory / 'index.html'
        if not index.is_file():
            raise HTTPException(status_code=503, detail='Web build unavailable. Build the web project first.')
        return FileResponse(index, status_code=status_code, media_type='text/html',
                            headers={'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff'})

    @app.get('/paper-sw.js', include_in_schema=False)
    def paper_worker():
        if not (directory / 'paper-sw.js').is_file(): raise HTTPException(404)
        return FileResponse(directory / 'paper-sw.js', media_type='application/javascript',
            headers={'Cache-Control': 'no-cache', 'Service-Worker-Allowed': '/'})

    @app.get('/offline-shell.html', include_in_schema=False)
    def offline_shell():
        return page()

    @app.get('/login', include_in_schema=False)
    def login_page():
        return page()

    def account_or_redirect(request: Request, sessions: SessionService):
        token = request.cookies.get(COOKIE_NAME)
        try:
            if not token:
                raise AttemptUnauthorized('Login required')
            return sessions.authenticate(token)
        except AttemptUnauthorized:
            return RedirectResponse('/login', status_code=303, headers={'Cache-Control': 'no-store'})

    @app.get('/invite', include_in_schema=False)
    def invite_page(request: Request, sessions: SessionService = Depends(get_session_service)):
        account = account_or_redirect(request, sessions)
        if isinstance(account, RedirectResponse):
            return account
        if account.has_beta_access:
            return RedirectResponse('/app', status_code=303, headers={'Cache-Control': 'no-store'})
        return page()

    @app.get('/app', include_in_schema=False)
    @app.get('/app/paper', include_in_schema=False)
    def application_page(request: Request, sessions: SessionService = Depends(get_session_service)):
        account = account_or_redirect(request, sessions)
        if isinstance(account, RedirectResponse):
            return account
        if not account.has_beta_access:
            return RedirectResponse('/invite', status_code=303, headers={'Cache-Control': 'no-store'})
        return page()

    @app.get('/admin', include_in_schema=False)
    def admin_page(request: Request, sessions: SessionService = Depends(get_session_service)):
        account = account_or_redirect(request, sessions)
        if isinstance(account, RedirectResponse):
            return account
        # The public shell contains no account data. React renders the denial and
        # the user's own ID after its authenticated session request.
        return page(200 if is_operator(account) else 403)

    app.mount('/assets', StaticFiles(directory=directory / 'assets', check_dir=False), name='web-assets')
