import html
from datetime import datetime, timedelta
from typing import Dict, List, Optional
from uuid import UUID

from src import scheduler, config
from src.logger import logger
from src.activity.actor import as_job
from src.activity.service import record
from src.accounts.models import Account
from src.accounts.service import (
    get_accounts,
    update_account_status,
    remove_account,
    get_account_by_uuid_and_email,
    get_account_by_email,
    update_account_used_traffic,
    create_account_used_traffic,
)
from src.commerce.service import get_reserved_order
from src.database import GetDB
from src.hosts.schemas import HostConnection
from src.hosts.service import get_host
from src.inbounds.refresh import (
    NO_ANSWER,
    apply_list,
    apply_reply,
    contact_error,
    find_row,
    on_node,
    record_contact,
)
from src.inbounds.service import get_inbounds
from src.middleware.x_ui import XUI, XUIAuthenticationError
from src.messages import (
    REMOVAL_WARNING_NOTIFICATION,
    USER_NOTIFICATION_ACCOUNT_EXPIRED_RESERVE,
)
from src.notification.models import Notification
from src.notification.schemas import (
    NotificationCreate,
    NotificationStatus,
    NotificationType,
)
from src.notification.service import create_notification, renew_keyboard
from src.telegram.user import messages, captions
from src.users.models import User


def _close_xui_cache(cache: Dict[int, Optional[XUI]]) -> None:
    for xui in cache.values():
        close_fn = getattr(xui, "close", None)
        if callable(close_fn):
            close_fn()


def _get_xui_for_host(
    db,
    host_id: int,
    cache: Dict[int, Optional[XUI]],
    host_obj=None,
    errors: Optional[Dict[int, Optional[str]]] = None,
) -> Optional[XUI]:
    """`errors` gets the text for the admin when the sign-in fails."""
    if host_id in cache:
        return cache[host_id]

    host = host_obj if host_obj is not None else get_host(db, host_id)
    if not host or not host.enable:
        cache[host_id] = None
        return None

    try:
        xui = XUI(host=HostConnection.from_orm(host))
        cache[host_id] = xui
        return xui
    except Exception as error:
        # any other text can quote the API token or the panel path
        ours = isinstance(error, XUIAuthenticationError)
        logger.error(
            f"Could not connect to host {host.name}: "
            f"{error if ours else type(error).__name__}"
        )
        if errors is not None:
            errors[host_id] = contact_error(error)
        cache[host_id] = None
        return None


def delete_client_in_all_inbounds(db, db_account: Account) -> None:
    xui_cache: Dict[int, Optional[XUI]] = {}
    try:
        inbounds, count = get_inbounds(db=db, enable=1)
        for inbound in inbounds:
            logger.info(f"Inbound Remark: {inbound.remark}")
            logger.info(f"Inbound Id: {inbound.id}")
            logger.info(f"Inbound host ID: {inbound.host_id}")

            if not inbound.enable or not inbound.host or not inbound.host.enable:
                logger.info("Skip this inbound because it is disabled.")
                continue

            if inbound.paused:
                logger.info("Skip this inbound: missing or another type in x-ui.")
                continue

            xui = _get_xui_for_host(db, inbound.host_id, xui_cache, inbound.host)
            if xui is None:
                continue

            logger.info("Host name: " + inbound.host.name)

            account_unique_email = xui.api.get_account_email_prefix(
                inbound.key, db_account.email
            )

            logger.info(f"Account id {db_account.id}, inbound key {inbound.key}")

            client_stat = xui.api.get_client_stat(email=account_unique_email)

            if client_stat is not None:
                deleted = xui.api.delete_client(
                    inbound_id=inbound.key,
                    uuid=db_account.uuid,
                    email=account_unique_email,
                )
                if not deleted:
                    logger.error("Error in delete account in this inbound!")
                    raise RuntimeError("Failed to delete client in inbound")
                else:
                    logger.info("Client Successfully deleted in this inbound!")
            else:
                logger.info("Client does not exist in this inbound yet")
    finally:
        _close_xui_cache(xui_cache)


def update_client_in_all_inbounds(
    db, db_account: Account, enable: bool = False
) -> None:
    xui_cache: Dict[int, Optional[XUI]] = {}
    try:
        inbounds, count = get_inbounds(db=db, enable=1)
        for inbound in inbounds:
            logger.info(f"Inbound Remark: {inbound.remark}")
            logger.info(f"Inbound Id: {inbound.id}")
            logger.info(f"Inbound host ID: {inbound.host_id}")

            if not inbound.enable or not inbound.host or not inbound.host.enable:
                logger.info("Skip this inbound because it is disabled.")
                continue

            if inbound.paused:
                logger.info("Skip this inbound: missing or another type in x-ui.")
                continue

            xui = _get_xui_for_host(db, inbound.host_id, xui_cache, inbound.host)
            if xui is None:
                continue

            logger.info("Host name: " + inbound.host.name)

            account_unique_email = xui.api.get_account_email_prefix(
                inbound.key, db_account.email
            )

            client_stat = xui.api.get_client_stat(email=account_unique_email)

            if client_stat is not None:
                updated = xui.api.update_client(
                    inbound_id=inbound.key,
                    email=account_unique_email,
                    uuid=db_account.uuid,
                    enable=enable,
                    ip_limit=db_account.ip_limit,
                    flow=inbound.flow,
                    protocol=inbound.protocol,
                )
                if not updated:
                    logger.error(
                        f"Failed to update client {account_unique_email} in inbound {inbound.key}"
                    )
            else:
                logger.info("Client does not exist in this inbound yet")
    finally:
        _close_xui_cache(xui_cache)


def _is_uuid(value: Optional[str]) -> bool:
    # A masked or non-UUID credential must not trigger an update on every run.
    try:
        return bool(value) and str(UUID(value)) == value.lower()
    except ValueError:
        return False


def clean_up_inbounds() -> None:
    logger.info("Start Cleanup Inbounds")
    start = datetime.utcnow().timestamp()

    with GetDB() as db:
        xui_cache: Dict[int, Optional[XUI]] = {}
        try:
            inbounds, count = get_inbounds(db=db, enable=1)
            # a rollback would expire them: a deleted or edited row in mid-run
            db.expunge_all()
            for inbound in inbounds:
                try:
                    if (
                        not inbound.enable
                        or not inbound.host
                        or not inbound.host.enable
                    ):
                        logger.info("Skip this inbound because it is disabled.")
                        continue

                    logger.info(
                        f"Cleanup - Inbound Host: {inbound.host.name} and Inbound Remark: {inbound.remark} with key {inbound.key}"
                    )

                    xui = _get_xui_for_host(
                        db, inbound.host_id, xui_cache, inbound.host
                    )
                    if xui is None:
                        continue

                    remote_inbound = xui.api.get_inbound(inbound.key)

                    if remote_inbound is None:
                        logger.warning(
                            f"No reply for Inbound Remark: {inbound.remark} with key {inbound.key} in {inbound.host.name}"
                        )
                        continue

                    if not apply_reply(db, inbound, remote_inbound):
                        logger.warning(
                            f"Inbound {inbound.id} is paused or edited meanwhile: no cleanup"
                        )
                        continue

                    remote_inbound_clients = xui.api.clients_in(remote_inbound)

                    emails_to_disable: List[str] = []
                    emails_to_enable: List[str] = []
                    emails_to_delete: List[str] = []

                    for client in remote_inbound_clients:
                        client_email = client.get("email")
                        if not client_email:
                            continue

                        uuid = xui.api.extract_client_uuid(client)
                        enable = bool(client.get("enable", True))
                        account_email = xui.api.get_account_real_email(client_email)

                        logger.debug(f"Client Email: {client_email}")
                        logger.debug(f"Account Email: {account_email}")
                        logger.debug(f"Client Status: {enable}")

                        if account_email is None:
                            logger.warning(
                                "This client is not handle with Elora Panel! Skip!"
                            )
                            continue

                        account = (
                            get_account_by_uuid_and_email(
                                db=db, uuid=uuid, email=account_email
                            )
                            if uuid
                            else None
                        )

                        if account is None and _is_uuid(uuid):
                            # Link replaced: same service, new UUID. Push the stored
                            # UUID instead of deleting the client with its traffic.
                            by_email = get_account_by_email(db=db, email=account_email)
                            if (
                                by_email is not None
                                and by_email.host_zone_id == inbound.host.host_zone_id
                            ):
                                if not xui.api.update_client(
                                    inbound_id=inbound.key,
                                    email=client_email,
                                    uuid=by_email.uuid,
                                    enable=by_email.enable,
                                    ip_limit=by_email.ip_limit,
                                    flow=inbound.flow,
                                    protocol=inbound.protocol,
                                ):
                                    logger.error(
                                        f"Failed to update client {client_email} in inbound {inbound.key}; will retry"
                                    )
                                continue

                        if (
                            account is None
                            or account.host_zone_id != inbound.host.host_zone_id
                        ):
                            logger.warning(
                                f"Queue client email {client_email} for deletion in inbound {inbound.key}"
                            )
                            emails_to_delete.append(client_email)
                            continue

                        if not account.enable and enable:
                            logger.info(
                                f"Queue client email {client_email} to disable in inbound {inbound.key}"
                            )
                            emails_to_disable.append(client_email)
                        elif account.enable and not enable:
                            logger.info(
                                f"Queue client email {client_email} to enable in inbound {inbound.key}"
                            )
                            emails_to_enable.append(client_email)

                    if emails_to_disable:
                        if not xui.api.bulk_disable_clients(emails_to_disable):
                            logger.error(
                                f"Error bulk-disabling {len(emails_to_disable)} client(s) in inbound {inbound.key}"
                            )

                    if emails_to_enable:
                        if not xui.api.bulk_enable_clients(emails_to_enable):
                            logger.error(
                                f"Error bulk-enabling {len(emails_to_enable)} client(s) in inbound {inbound.key}"
                            )

                    if emails_to_delete:
                        if not xui.api.bulk_delete_clients(
                            emails_to_delete, keep_traffic=False
                        ):
                            logger.error(
                                f"Error bulk-deleting {len(emails_to_delete)} client(s) in inbound {inbound.key}"
                            )
                        else:
                            logger.info(
                                f"Successfully deleted {len(emails_to_delete)} client(s) in inbound {inbound.key}"
                            )

                except Exception as error:
                    logger.error(
                        f"Could not clean up inbound {inbound.id}: {type(error).__name__}"
                    )
        finally:
            _close_xui_cache(xui_cache)
    end = datetime.utcnow().timestamp()
    logger.info(f"End Cleanup Inbounds in {end - start} Sec")


def sync_new_accounts() -> None:
    with GetDB() as db:
        logger.info("Start syncing new accounts in all inbounds")
        start = datetime.utcnow().timestamp()

        xui_cache: Dict[int, Optional[XUI]] = {}
        # by host: None once x-ui answered, else the error text
        contacts: Dict[int, Optional[str]] = {}
        remote_lists: Dict[int, Optional[List[dict]]] = {}
        remote_options: Dict[int, Optional[List[dict]]] = {}
        try:
            active_accounts = get_accounts(
                db=db, return_with_count=False, filter_enable=True, enable=True
            )
            inbounds, count = get_inbounds(db=db, enable=1)
            # a rollback would expire them: a deleted or edited row in mid-run
            db.expunge_all()
            for inbound in inbounds:
                host_name = inbound.host.name if inbound.host else str(inbound.host_id)
                try:
                    if (
                        not inbound.enable
                        or not inbound.host
                        or not inbound.host.enable
                    ):
                        logger.info("Skip this inbound because it is disabled.")
                        continue

                    logger.info(f"Host {host_name} Inbound Remark: {inbound.remark}")

                    host_id = inbound.host_id
                    xui = _get_xui_for_host(
                        db, host_id, xui_cache, inbound.host, contacts
                    )
                    if xui is None:
                        continue

                    contacts.setdefault(host_id, NO_ANSWER)
                    remote_inbound = xui.api.get_inbound(inbound.key)

                    if remote_inbound is None:
                        logger.warning(
                            f"No reply for Inbound Remark: {inbound.remark} with key {inbound.key} in {host_name}"
                        )
                        if host_id not in remote_lists:
                            remote_lists[host_id] = xui.api.list_inbounds()
                        if remote_lists[host_id] is not None:
                            contacts[host_id] = None
                            apply_list(db, [inbound], remote_lists[host_id])
                        continue

                    contacts[host_id] = None
                    if on_node(remote_inbound) and host_id not in remote_options:
                        remote_options[host_id] = xui.api.list_options()
                    option = find_row(remote_options.get(host_id), inbound.key)
                    if not apply_reply(db, inbound, remote_inbound, option):
                        logger.warning(
                            f"Inbound {inbound.id} is paused or edited meanwhile: nothing added"
                        )
                        continue

                    remote_inbound_clients = xui.api.clients_in(remote_inbound)

                    remote_emails = {
                        client.get("email", "")
                        for client in remote_inbound_clients
                        if client.get("email")
                    }
                    entries_to_add = []
                    flow_value = inbound.flow if inbound.flow else ""
                    proto_value = inbound.protocol

                    for account in active_accounts:
                        if not account.enable:
                            logger.debug("Account is disable, skipped to add!")
                            continue

                        if account.host_zone_id != inbound.host.host_zone_id:
                            continue

                        account_unique_email = xui.api.get_account_email_prefix(
                            inbound.key, account.email
                        )

                        if account_unique_email not in remote_emails:
                            logger.info(
                                f"Queue client to add in inbound {inbound.key}: {account.email}"
                            )
                            entries_to_add.append(
                                xui.api.build_client_entry(
                                    email=account_unique_email,
                                    uuid=account.uuid,
                                    inbound_id=inbound.key,
                                    flow=flow_value,
                                    ip_limit=account.ip_limit,
                                    protocol=proto_value,
                                )
                            )

                    if entries_to_add:
                        if not xui.api.bulk_add_clients(entries_to_add):
                            logger.error(
                                f"Error bulk-adding {len(entries_to_add)} client(s) in inbound {inbound.key} on {host_name}"
                            )
                except Exception as error:
                    logger.error(
                        f"Could not sync new accounts in host {host_name} inbound {inbound.remark}[{inbound.key}]: {type(error).__name__}"
                    )
                    continue
            for host_id, error_text in contacts.items():
                record_contact(db, host_id, error_text)
        finally:
            _close_xui_cache(xui_cache)
        end = datetime.utcnow().timestamp()
        logger.info(f"End Sync new accounts in all Inbounds in {end - start} Sec")


def sync_accounts_traffic() -> None:
    with GetDB() as db:
        start = datetime.utcnow().timestamp()

        logger.info(
            "Start syncing accounts traffic from all inbounds " + str(datetime.now())
        )

        xui_cache: Dict[int, Optional[XUI]] = {}
        try:
            inbounds, count = get_inbounds(db=db, enable=1)
            for inbound in inbounds:
                host_name = inbound.host.name if inbound.host else str(inbound.host_id)
                try:
                    logger.info(
                        f"Calculate client state in inbound {inbound.remark} with key {inbound.key} on {host_name}"
                    )

                    if (
                        not inbound.enable
                        or not inbound.host
                        or not inbound.host.enable
                    ):
                        logger.info("Skip this inbound because it is disabled.")
                        continue

                    xui = _get_xui_for_host(
                        db, inbound.host_id, xui_cache, inbound.host
                    )
                    if xui is None:
                        continue

                    remote_inbound_client_stats = xui.api.get_inbound_client_stats(
                        inbound.key
                    )

                    if (
                        remote_inbound_client_stats
                        and len(remote_inbound_client_stats) > 0
                    ):
                        for client_stat in remote_inbound_client_stats:
                            client_email = client_stat.get("email")
                            if not client_email:
                                continue
                            enable = client_stat.get("enable", True)
                            account_email = xui.api.get_account_real_email(client_email)

                            logger.debug(f"Client Email: {client_email}")
                            logger.debug(f"Account Email: {account_email}")
                            logger.debug(f"Client Status: {enable}")

                            if account_email is None:
                                logger.warning(
                                    "This client is not handle with Elora Panel! Skip!"
                                )
                                continue

                            db_account = get_account_by_email(
                                db=db, email=account_email
                            )

                            if db_account:
                                if not db_account.enable:
                                    logger.debug(
                                        "Account is disable, skipped to update traffic!"
                                    )
                                    continue

                                download = (
                                    int(client_stat.get("down") or 0)
                                    * config.GLOBAL_TRAFFIC_RATIO
                                )
                                upload = (
                                    int(client_stat.get("up") or 0)
                                    * config.GLOBAL_TRAFFIC_RATIO
                                )

                                used_traffic = download + upload

                                if used_traffic > 0:
                                    logger.debug(f"Client Upload: {upload}")
                                    logger.debug(f"Client Download: {download}")
                                    logger.debug(
                                        f"Client total usage: {used_traffic} with ratio {config.GLOBAL_TRAFFIC_RATIO}"
                                    )

                                    reset = xui.api.reset_client_traffic(
                                        inbound_id=inbound.key, email=client_email
                                    )

                                    if reset:
                                        create_account_used_traffic(
                                            db=db,
                                            db_account=db_account,
                                            upload=upload,
                                            download=download,
                                        )
                                        update_account_used_traffic(
                                            db=db,
                                            db_account=db_account,
                                            used_traffic=used_traffic
                                            + db_account.used_traffic,
                                        )
                                        logger.info(
                                            f"Traffic updated and reset successfully in {inbound.remark}[{inbound.key}] for {account_email}"
                                        )
                                    else:
                                        logger.warning(
                                            f"Could not reset traffic in target inbound {inbound.remark}[{inbound.key}] for {account_email}"
                                        )
                            else:
                                logger.warning(
                                    f"We could not found Account with email {account_email}"
                                )
                except Exception as error:
                    logger.error(error)
                    logger.error(
                        f"Could not sync traffics in host {host_name} and inbound {inbound.remark} with key {inbound.key}"
                    )
                    continue
        finally:
            _close_xui_cache(xui_cache)

        # for db_account in get_accounts(db=db, return_with_count=False):
        #     try:
        #         logger.debug(f"Account uuid: {db_account.uuid}")
        #         logger.debug(f"Account email: {db_account.email}")
        #         logger.debug(f"Account Expire time: {db_account.expired_at}")
        #         logger.debug(f"Account Status: {db_account.enable}")
        #
        #         if not db_account.enable:
        #             logger.debug("Account is disable, skipped to update traffic!")
        #             continue
        #
        #         account_sum_used_traffic = get_account_used_traffic(
        #             db=db, db_account=db_account, delta=0
        #         )
        #
        #         if account_sum_used_traffic:
        #             used_traffic = (
        #                 account_sum_used_traffic.upload
        #                 + account_sum_used_traffic.download
        #             )
        #
        #             update_account_used_traffic(
        #                 db=db, db_account=db_account, used_traffic=used_traffic
        #             )
        #     except Exception as error:
        #         logger.error(error)
        #         logger.error(f"Could not sync traffics for account {db_account.email} ")
        #         continue

        end = datetime.utcnow().timestamp()
        logger.info(
            f"End syncing accounts traffic from all inbounds in {int(end - start)} Sec"
        )


def _expired_message(db, account: Account, due: str) -> str:
    # a paid reserve starts at the next order run, so do not ask for a purchase
    template = (
        USER_NOTIFICATION_ACCOUNT_EXPIRED_RESERVE
        if get_reserved_order(db, account.id)
        else messages.USER_NOTIFICATION_ACCOUNT_EXPIRED
    )
    return template.format(
        id=account.email,
        service_title=html.escape(account.service_title or captions.NO_NAME),
        due=due,
    )


def _expired_keyboard(db, account: Account):
    # a reserve starts by itself: no renew button then
    return None if get_reserved_order(db, account.id) else renew_keyboard(account)


def _mark_ban(db, account: Account, banned: bool, still) -> bool:
    """Set the ban mark only if the row is `still` as it was read: a refund may
    have turned the service off for good since."""
    return bool(
        db.query(Account)
        .filter(Account.id == account.id, still.is_(True))
        .update({Account.disabled_by_ban: banned})
    )


def _apply_or_lift_ban(db, account: Account, banned_users: Dict[int, User]) -> bool:
    """Turn a banned customer's service off (marked), or back on once the ban is lifted.

    Returns True when the service is banned and the expiry checks must not run.
    """
    user = account.user
    if user is not None and user.banned:
        if account.enable and _mark_ban(db, account, True, Account.enable):
            logger.info(f"Account {account.id} is disabled: its customer is banned")
            record(
                db,
                "account.disabled",
                user_id=account.user_id,
                account_id=account.id,
                summary=f"Account {account.email} disabled",
                details={"reason": "customer banned"},
            )
            update_account_status(db=db, db_account=account, enable=False)
            banned_users[user.id] = user
        return True

    if account.disabled_by_ban and _mark_ban(
        db, account, False, Account.disabled_by_ban
    ):
        logger.info(f"Account {account.id} is enabled: the ban is lifted")
        record(
            db,
            "account.enabled",
            user_id=account.user_id,
            account_id=account.id,
            summary=f"Account {account.email} enabled",
            details={"reason": "ban lifted"},
        )
        update_account_status(db=db, db_account=account, enable=True)
    return False


def _review_account(db, account: Account, now: float, banned_users: Dict[int, User]):
    if _apply_or_lift_ban(db, account, banned_users):
        return

    account_expire_time = 0
    if account.expired_at:
        account_expire_time = account.expired_at.timestamp()

    if (0 < account_expire_time <= now) and account.enable:
        logger.info("Account has been expired due to expired time.")
        logger.info(f"Account id: {account.id}")
        logger.info(f"Account email: {account.email}")
        logger.info(f"Account Expire time: {account.expired_at}")
        logger.info(f"Account status: {account.enable}")
        record(
            db,
            "account.expired",
            user_id=account.user_id,
            account_id=account.id,
            summary=f"Account {account.email} ended, its time is over",
            details={"reason": "time"},
        )
        update_account_status(db=db, db_account=account, enable=False)

        _send_notification(
            db=db,
            db_user=account.user,
            message=_expired_message(db, account, captions.EXPIRE_TIME),
            type_=NotificationType.account,
            keyboard=_expired_keyboard(db, account),
        )

    elif account.used_traffic >= account.data_limit > 0 and account.enable:
        logger.info("Account has been expired due to exceeded Data limit usage.")
        logger.info(f"Account id: {account.id}")
        logger.info(f"Account email: {account.email}")
        logger.info(f"Account Expire time: {account.expired_at}")
        logger.info(f"Account status: {account.enable}")

        record(
            db,
            "account.expired",
            user_id=account.user_id,
            account_id=account.id,
            summary=f"Account {account.email} ended, its traffic is used up",
            details={"reason": "traffic"},
        )
        update_account_status(db=db, db_account=account, enable=False)

        _send_notification(
            db=db,
            db_user=account.user,
            message=_expired_message(db, account, captions.EXCEEDED_DATA_LIMIT),
            type_=NotificationType.account,
            keyboard=_expired_keyboard(db, account),
        )


def review_accounts():
    now = datetime.utcnow().timestamp()
    logger.info("Start Review Accounts")

    with GetDB() as db:
        banned_users: Dict[int, User] = {}  # one note per customer, not per service
        # ids only: the rows are loaded one by one, so a deleted row cannot
        # break the error log (its id is already known)
        account_ids = [row.id for row in get_accounts(db=db, return_with_count=False)]
        for account_id in account_ids:
            try:
                account = (
                    db.query(Account)
                    .populate_existing()
                    .filter(Account.id == account_id)
                    .first()
                )
                if account is None:  # removed since the list was read
                    continue
                _review_account(db, account, now, banned_users)
            except Exception as error:
                # one service must not stop the others
                db.rollback()
                logger.error(
                    f"Review failed for account {account_id}: {type(error).__name__}"
                )

        for user_id, user in banned_users.items():
            try:
                _send_notification(
                    db=db,
                    db_user=user,
                    message=messages.banned_note(),
                    type_=NotificationType.account,
                )
            except Exception as error:
                db.rollback()
                logger.error(
                    f"Ban note failed for user {user_id}: {type(error).__name__}"
                )
    logger.info("End Review Accounts")


def sync_accounts_status():
    now = datetime.utcnow().timestamp()
    logger.info("Start Sync accounts status " + str(datetime.now()))

    with GetDB() as db:
        for account in get_accounts(db=db, return_with_count=False):
            second_ago_updated = 0
            if account.modified_at:
                second_ago_updated = now - account.modified_at.timestamp()

            if second_ago_updated < config.REVIEW_ACCOUNTS_INTERVAL * 2:
                logger.info(f"Account id: {account.id}")
                logger.info(f"Account email: {account.email}")
                logger.info(f"Account expire time: {account.expired_at}")
                logger.info(f"Account status: {account.enable}")
                logger.info((f"Account modified at: {account.modified_at}"))
                if account.enable:
                    update_client_in_all_inbounds(
                        db=db, db_account=account, enable=True
                    )
                    logger.info(
                        f"Account with email {account.email} enable successfully"
                    )

                else:
                    update_client_in_all_inbounds(
                        db=db, db_account=account, enable=False
                    )
                    logger.info(
                        f"Account with email {account.email} disable successfully"
                    )
            else:
                logger.debug(f"Skip Account with email {account.email}")


REMOVAL_WARNING_MARKER = "removal_warning"


def _removal_warning(db, db_account: Account) -> Optional[Notification]:
    """The warning for this disabled period: a renewed account ends again with a new one."""
    query = db.query(Notification).filter(
        Notification.account_id == db_account.id,
        Notification.details == REMOVAL_WARNING_MARKER,
    )
    if db_account.modified_at:
        query = query.filter(Notification.created_at > db_account.modified_at)
    return query.order_by(Notification.created_at).first()


def _warn_before_removal(db, db_account: Account) -> None:
    create_notification(
        db=db,
        db_user=db_account.user,
        db_account=db_account,
        notification=NotificationCreate(
            user_id=db_account.user_id,
            approve=True,
            level=0,
            message=REMOVAL_WARNING_NOTIFICATION.format(
                service_title=html.escape(db_account.service_title or captions.NO_NAME),
                account_email=db_account.email,
            ),
            type=NotificationType.account,
            details=REMOVAL_WARNING_MARKER,
            keyboard=renew_keyboard(db_account),
        ),
    )


def _is_banned(db, user_id: Optional[int]) -> bool:
    # a column read: the User row held in this long session may be old
    if user_id is None:
        return False
    return bool(db.query(User.banned).filter(User.id == user_id).scalar())


def _held_by_ban(db, account_id: int, user_id: Optional[int]) -> bool:
    """Banned, or lifted but not yet turned back on by the review job."""
    marked = db.query(Account.disabled_by_ban).filter(Account.id == account_id).scalar()
    return bool(marked) or _is_banned(db, user_id)


def remove_disabled_accounts(last_days: int, now: Optional[datetime] = None):
    # modified_at and created_at are written with utcnow
    now = now or datetime.utcnow()
    last_day_later = now - timedelta(days=last_days)

    logger.info(
        f"Remove accounts that disabled before last {last_days} days/ {last_day_later}"
    )

    with GetDB() as db:
        # ids only: the rows are re-read one by one, as the list gets old during the run
        account_ids = [
            row.id
            for row in get_accounts(
                db=db, return_with_count=False, filter_enable=True, enable=False
            )
        ]
        for account_id in account_ids:
            try:
                db_account = (
                    db.query(Account)
                    .populate_existing()
                    .filter(Account.id == account_id)
                    .first()
                )
                # deleted or enabled again since the list was read
                if db_account is None or db_account.enable:
                    continue

                # disabled by a ban is not removed
                if _held_by_ban(db, account_id, db_account.user_id):
                    continue

                # waits disabled for its reserve; removal would cost the customer the link
                if get_reserved_order(db, account_id):
                    continue

                if db_account.is_test:
                    pass  # no warning for tests: today's rule
                elif db_account.modified_at and db_account.modified_at < last_day_later:
                    warning = _removal_warning(db, db_account)
                    if warning is None:
                        _warn_before_removal(db, db_account)
                        continue
                    # a failed warning counts too, so a blocked bot does not keep accounts
                    if (
                        warning.status == NotificationStatus.pending
                        or warning.created_at > now - timedelta(days=1)
                    ):
                        continue
                else:
                    continue
            except Exception as error:
                db.rollback()
                logger.error(
                    f"Removal check failed for account {account_id}: {type(error).__name__}"
                )
                continue

            logger.info(f"Try to delete disabled account {account_id}")
            delete_account(db=db, db_account=db_account)


def delete_account(db, db_account: Account):
    account_id = db_account.id
    try:
        # delete_client_in_all_inbounds(db=db, db_account=db_account)

        remove_account(db=db, db_account=db_account)

    except Exception as error:
        # a half-done write would break every later removal; no text, it may hold links
        db.rollback()
        logger.error(f"Error in delete account {account_id}: {type(error).__name__}")


def remove_unused_test_accounts(last_days: int):
    today = datetime.utcnow()
    last_day_later = today - timedelta(days=last_days)

    logger.info(
        f"Remove Test accounts that Not used and created before last {last_days} days/ {last_day_later}"
    )

    with GetDB() as db:
        for db_account in get_accounts(
            db=db, return_with_count=False, filter_enable=True, test_account=True
        ):
            if (
                db_account.modified_at
                and db_account.modified_at < last_day_later
                and db_account.used_traffic == 0
                and db_account.email.startswith(config.TEST_ACCOUNT_EMAIL_PREFIX)
                and not _held_by_ban(db, db_account.id, db_account.user_id)
            ):
                logger.info(f"Try to delete Test account {db_account.id}")
                delete_account(db=db, db_account=db_account)


def _send_notification(
    db,
    db_user: User,
    message: str,
    type_: NotificationType,
    level: int = 0,
    keyboard=None,
):
    create_notification(
        db=db,
        db_user=db_user,
        notification=NotificationCreate(
            user_id=db_user.id,
            approve=True,
            message=message,
            level=level,
            type=type_,
            keyboard=keyboard,
        ),
    )


@as_job("account review")
def run_review_account_jobs():
    logger.info(f"Start Review Account Jobs")
    review_accounts()
    clean_up_inbounds()
    # sync_accounts_status()
    logger.info(f"End Review Account Jobs")


@as_job("account removal")
def run_remove_disabled_accounts_jobs():
    remove_disabled_accounts(config.REMOVE_DISABLED_ACCOUNTS_LAST_DAYS)
    remove_unused_test_accounts(config.REMOVE_UNUSED_TEST_ACCOUNTS_LAST_DAYS)


if config.ENABLE_SYNC_ACCOUNTS:
    scheduler.add_job(
        func=run_review_account_jobs,
        max_instances=1,
        trigger="interval",
        seconds=config.REVIEW_ACCOUNTS_INTERVAL,
    )

    scheduler.add_job(
        func=sync_new_accounts,
        max_instances=1,
        trigger="interval",
        seconds=config.SYNC_ACCOUNTS_INTERVAL,
    )

    scheduler.add_job(
        func=sync_accounts_traffic,
        max_instances=1,
        trigger="interval",
        seconds=config.SYNC_ACCOUNTS_TRAFFIC_INTERVAL,
    )
else:
    logger.warning("Sync accounts JOBS are disabled!")

if config.ENABLE_REMOVE_DISABLED_ACCOUNTS:
    scheduler.add_job(
        func=run_remove_disabled_accounts_jobs,
        max_instances=1,
        trigger="interval",
        seconds=config.REMOVE_DISABLED_ACCOUNTS_JOB_INTERVAL,
    )
else:
    logger.warning("Remove disabled account JOBS are disabled!")
