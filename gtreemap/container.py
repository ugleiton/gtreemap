"""Monta as dependências do app (raiz de composição)."""
from __future__ import annotations

import os
from dataclasses import dataclass

from gtreemap.application.accounts import Accounts
from gtreemap.application.auth import AuthService
from gtreemap.application.cleanup import CleanupCandidates
from gtreemap.application.reports import GenerateReport
from gtreemap.application.scan import ScanRemote, ScanService
from gtreemap.application.status import GetStatus
from gtreemap.application.trash import TrashService
from gtreemap.config import WEB_DIR, Settings
from gtreemap.infrastructure.html_report import HtmlReportRenderer
from gtreemap.infrastructure.rclone import RcloneGateway
from gtreemap.infrastructure.report_files import ReportFiles


@dataclass
class Container:
    settings: Settings
    accounts: Accounts
    auth: AuthService
    reports: ReportFiles
    generate_report: GenerateReport
    scan_remote: ScanRemote
    scans: ScanService
    cleanup: CleanupCandidates
    trash: TrashService
    status: GetStatus


def build(settings: Settings) -> Container:
    gateway = RcloneGateway(settings.rclone_bin, settings.rclone_config, settings.tps,
                            os.path.join(WEB_DIR, "auth_done.html"))
    reports = ReportFiles(settings.out_dir)
    accounts = Accounts(gateway)
    auth = AuthService(gateway, accounts)
    generate = GenerateReport(reports, HtmlReportRenderer(os.path.join(WEB_DIR, "report.html")))
    cleanup = CleanupCandidates(reports)
    scan_remote = ScanRemote(gateway, accounts, reports, generate, cleanup)
    scans = ScanService(scan_remote)
    trash = TrashService(gateway, accounts, on_trashed=cleanup.forget)
    status = GetStatus(accounts, auth, scans, trash, reports,
                       env_client=bool(settings.google_client_id))
    return Container(settings, accounts, auth, reports, generate, scan_remote, scans,
                     cleanup, trash, status)
