import logging
from typing import cast

import voluptuous as vol
from aiohttp import ClientResponseError, ClientSession, ServerTimeoutError
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
)

from .const import (
    CONF_ACTION_CONFIGURE,
    CONF_ACTION_UNBIND,
    CONF_ACTION,
    CONF_EMAIL,
    CONF_IMEI,
    CONF_LOGIN_CODE,
    CONF_LOGIN_METHOD,
    CONF_PHONE_NUMBER,
    CONF_PHONE_PREFIX,
    CONF_TOKEN,
    CONFIG_FLOW_VERSION,
    DEFAULT_ENABLE_ALTITUDE_ENTITY,
    DEFAULT_ENABLE_LAST_TRIP_ENTITIES,
    DEFAULT_ENABLE_LAST_WARNING_ENTITY,
    DEFAULT_ENABLE_TODAY_STATISTICS_ENTITIES,
    DEFAULT_ENABLE_REVERSE_GEOCODING_ENTITY,
    DEFAULT_STRING,
    DEFAULT_UPDATE_INTERVAL_MINUTES,
    DOMAIN,
    ERROR_BIND_FAILED,
    ERROR_CANNOT_CONNECT,
    ERROR_LOGIN_CODE_FAILED,
    ERROR_UNKNOWN,
    LOGIN_METHOD_EMAIL,
    LOGIN_METHOD_PHONE,
    MAX_UPDATE_INTERVAL_MINUTES,
    MIN_UPDATE_INTERVAL_MINUTES,
    NAME,
    OPT_EMAIL,
    OPT_ENABLE_ALTITUDE_ENTITY,
    OPT_ENABLE_LAST_TRIP_ENTITIES,
    OPT_ENABLE_LAST_WARNING_ENTITY,
    OPT_ENABLE_TODAY_STATISTICS_ENTITIES,
    OPT_ENABLE_REVERSE_GEOCODING_ENTITY,
    OPT_UPDATE_INTERVAL,
    PHONE_PREFIXES,
)
from .errors import (
    BindFailed,
    CannotConnect,
    LoginCodeFailed,
)
from .vmoto_api import VmotoAPI

_LOGGER = logging.getLogger(__name__)


class ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = CONFIG_FLOW_VERSION

    def __init__(self) -> None:
        self._errors = {}
        self._session = None
        self._user_input = {
            CONF_LOGIN_METHOD: None,
            CONF_PHONE_PREFIX: PHONE_PREFIXES[0][1],
            CONF_PHONE_NUMBER: None,
            CONF_EMAIL: None,
            CONF_LOGIN_CODE: None,
        }

    async def async_step_reauth(self, user_input=None) -> FlowResult:
        self._errors = {}
        self._user_input |= user_input or {}
        return await self.async_step_user()

    async def async_step_user(self, user_input=None) -> FlowResult:
        if user_input:
            self._user_input |= user_input
            return await self.async_step_credentials()

        errors = self._errors
        self._errors = {}

        return cast(
            "FlowResult",
            self.async_show_form(
                step_id="user",
                data_schema=vol.Schema(
                    {
                        vol.Required(
                            CONF_LOGIN_METHOD,
                            default=(
                                self._user_input.get(CONF_LOGIN_METHOD)
                                if self._user_input.get(CONF_LOGIN_METHOD)
                                else LOGIN_METHOD_PHONE
                            ),
                        ): SelectSelector(
                            SelectSelectorConfig(
                                options=[LOGIN_METHOD_PHONE, LOGIN_METHOD_EMAIL],
                                translation_key=CONF_LOGIN_METHOD,
                            )
                        ),
                    }
                ),
                errors=errors,
            ),
        )

    async def async_step_credentials(self, user_input=None) -> FlowResult:
        if user_input:
            self._user_input |= user_input
            return await self.async_step_login_code()

        if self._user_input.get(CONF_LOGIN_METHOD) == LOGIN_METHOD_EMAIL:
            return cast(
                "FlowResult",
                self.async_show_form(
                    step_id="credentials",
                    data_schema=vol.Schema(
                        {
                            vol.Required(
                                CONF_EMAIL,
                                default=self._user_input.get(
                                    CONF_EMAIL, DEFAULT_STRING
                                ),
                            ): str,
                        }
                    ),
                ),
            )

        prefix_options = [
            SelectOptionDict(value=code, label=f"{name} ({code})")
            for name, code in PHONE_PREFIXES
        ]
        return cast(
            "FlowResult",
            self.async_show_form(
                step_id="credentials",
                data_schema=vol.Schema(
                    {
                        vol.Required(
                            CONF_PHONE_PREFIX,
                            default=str(
                                self._user_input.get(
                                    CONF_PHONE_PREFIX, PHONE_PREFIXES[0][1]
                                )
                            ),
                        ): SelectSelector(SelectSelectorConfig(options=prefix_options)),
                        vol.Required(
                            CONF_PHONE_NUMBER,
                            default=self._user_input.get(
                                CONF_PHONE_NUMBER, DEFAULT_STRING
                            ),
                        ): str,
                    }
                ),
            ),
        )

    async def async_step_login_code(self, user_input=None) -> FlowResult:
        if user_input:
            self._user_input |= user_input
            return await self.async_step_login()

        try:
            await self._get_login_code()

            return cast(
                "FlowResult",
                self.async_show_form(
                    step_id="login_code",
                    data_schema=vol.Schema(
                        {
                            vol.Required(CONF_LOGIN_CODE): str,
                        }
                    ),
                ),
            )
        except CannotConnect:
            self._errors["base"] = ERROR_CANNOT_CONNECT
        except LoginCodeFailed:
            self._errors["base"] = ERROR_LOGIN_CODE_FAILED
        except Exception as error:
            _LOGGER.exception(error)
            self._errors["base"] = ERROR_UNKNOWN

        return await self.async_step_user()

    async def async_step_login(self) -> FlowResult:
        try:
            self._user_input[CONF_TOKEN] = await self._login()
            entry_id = self.context.get("entry_id")

            if entry_id:
                entry = self.hass.config_entries.async_get_entry(entry_id)

                if entry:
                    self.hass.config_entries.async_update_entry(
                        entry, data=self._user_input
                    )
                    await self.hass.config_entries.async_reload(entry_id)

                return cast("FlowResult", self.async_abort(reason="reauth_successful"))

            # Check whether a device is bound before creating the entry. This does
            # not use user/newindex: the API rejects a repeated request, and the
            # coordinator requests it right after the entry is created.
            try:
                client = self._get_vmoto_client()
                bind_res = await client.get_bind_list()
                if not bind_res.get("data"):
                    return await self.async_step_bind_device()
            except Exception:
                pass  # If the check fails, proceed; the coordinator will surface the error

            return cast(
                "FlowResult", self.async_create_entry(title=NAME, data=self._user_input)
            )
        except CannotConnect:
            self._errors["base"] = ERROR_CANNOT_CONNECT
        except LoginCodeFailed:
            self._errors["base"] = ERROR_LOGIN_CODE_FAILED
        except Exception as error:
            _LOGGER.exception(error)
            self._errors["base"] = ERROR_UNKNOWN

        return await self.async_step_user()

    async def async_step_bind_device(self, user_input=None) -> FlowResult:
        if user_input:
            try:
                await self._bind_device(user_input[CONF_IMEI])
            except BindFailed:
                self._errors["base"] = ERROR_BIND_FAILED
            except CannotConnect:
                self._errors["base"] = ERROR_CANNOT_CONNECT
            except Exception as error:
                _LOGGER.exception(error)
                self._errors["base"] = ERROR_UNKNOWN
            else:
                return cast(
                    "FlowResult",
                    self.async_create_entry(title=NAME, data=self._user_input),
                )

        errors = self._errors
        self._errors = {}

        return cast(
            "FlowResult",
            self.async_show_form(
                step_id="bind_device",
                data_schema=vol.Schema({vol.Required(CONF_IMEI): str}),
                errors=errors,
            ),
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return VmotoOptionsFlowHandler(config_entry)

    async def _login(self):
        try:
            client = self._get_vmoto_client()
            await client.login(self._user_input.get(CONF_LOGIN_CODE, DEFAULT_STRING))

            token = client.get_token()

            return token
        except ServerTimeoutError as error:
            raise CannotConnect from error
        except ClientResponseError as error:
            if error.status == 400:
                raise LoginCodeFailed from error

            _LOGGER.error(error)

            raise error

    async def _get_login_code(self) -> None:
        try:
            client = self._get_vmoto_client()

            await client.get_login_code()
        except ServerTimeoutError as error:
            raise CannotConnect from error
        except ClientResponseError as error:
            if error.status == 400:
                raise LoginCodeFailed from error

            _LOGGER.error(error)

            raise error

    async def _bind_device(self, device_no: str) -> None:
        try:
            client = self._get_vmoto_client()

            await client.bind_device(device_no)
        except ServerTimeoutError as error:
            raise CannotConnect from error
        except ClientResponseError as error:
            if error.status == 400:
                raise BindFailed from error

            _LOGGER.error(error)

            raise error

    def _get_session(self) -> ClientSession:
        if not self._session or self._session.closed:
            self._session = async_create_clientsession(self.hass)

        return self._session

    def _get_vmoto_client(self) -> VmotoAPI:
        phone_prefix_raw = self._user_input.get(CONF_PHONE_PREFIX)
        return VmotoAPI(
            self._get_session(),
            phone_prefix=(
                int(phone_prefix_raw) if phone_prefix_raw is not None else None
            ),
            phone_number=self._user_input.get(CONF_PHONE_NUMBER),
            email=self._user_input.get(CONF_EMAIL),
            token=self._user_input.get(CONF_TOKEN),
        )


class VmotoOptionsFlowHandler(config_entries.OptionsFlow):
    def __init__(self, config_entry) -> None:
        self._config_entry = config_entry
        self.options = dict(config_entry.options)
        self._errors: dict[str, str] = {}

    def _get_coordinator(self):
        return self.hass.data.get(DOMAIN, {}).get(self._config_entry.entry_id)

    async def _unbind_device(self) -> None:
        coordinator = self._get_coordinator()
        device_no = coordinator._device_no

        try:
            await coordinator._client.unbind_device(device_no)
        except ServerTimeoutError as error:
            raise CannotConnect from error
        except ClientResponseError as error:
            _LOGGER.error(error)

            raise error

    async def async_step_init(self, user_input=None) -> FlowResult:
        return await self.async_step_menu()

    async def async_step_menu(self, user_input=None) -> FlowResult:
        if user_input is not None:
            action = user_input[CONF_ACTION]

            if action == CONF_ACTION_CONFIGURE:
                return await self.async_step_user()
            if action == CONF_ACTION_UNBIND:
                return await self.async_step_confirm_unbind()

        return cast(
            "FlowResult",
            self.async_show_form(
                step_id="menu",
                data_schema=vol.Schema(
                    {
                        vol.Required(CONF_ACTION): SelectSelector(
                            SelectSelectorConfig(
                                options=[CONF_ACTION_CONFIGURE, CONF_ACTION_UNBIND],
                                translation_key=CONF_ACTION,
                            )
                        ),
                    }
                ),
            ),
        )

    async def async_step_confirm_unbind(self, user_input=None) -> FlowResult:
        if user_input is not None:
            try:
                await self._unbind_device()
            except Exception as error:
                _LOGGER.exception(error)
                self._errors["base"] = ERROR_UNKNOWN
            else:
                await self.hass.config_entries.async_remove(self._config_entry.entry_id)
                return cast("FlowResult", self.async_abort(reason="unbind_successful"))

        errors = self._errors
        self._errors = {}

        return cast(
            "FlowResult",
            self.async_show_form(
                step_id="confirm_unbind",
                data_schema=vol.Schema({}),
                errors=errors,
            ),
        )

    async def async_step_user(self, user_input=None) -> FlowResult:
        if user_input is not None:
            self.options |= user_input

            return await self._update_options()

        return cast(
            "FlowResult",
            self.async_show_form(
                step_id="user",
                description_placeholders={
                    "nominatim_url": "https://nominatim.org/release-docs/develop/api/Reverse/#other"
                },
                data_schema=vol.Schema(
                    {
                        vol.Required(
                            OPT_UPDATE_INTERVAL,
                            default=self.options.get(
                                OPT_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL_MINUTES
                            ),
                        ): selector.selector(
                            {
                                "number": {
                                    "min": MIN_UPDATE_INTERVAL_MINUTES,
                                    "max": MAX_UPDATE_INTERVAL_MINUTES,
                                }
                            }
                        ),
                        vol.Required(
                            OPT_ENABLE_LAST_WARNING_ENTITY,
                            default=self.options.get(
                                OPT_ENABLE_LAST_WARNING_ENTITY,
                                DEFAULT_ENABLE_LAST_WARNING_ENTITY,
                            ),
                        ): selector.selector({"boolean": {}}),
                        vol.Required(
                            OPT_ENABLE_LAST_TRIP_ENTITIES,
                            default=self.options.get(
                                OPT_ENABLE_LAST_TRIP_ENTITIES,
                                DEFAULT_ENABLE_LAST_TRIP_ENTITIES,
                            ),
                        ): selector.selector({"boolean": {}}),
                        vol.Required(
                            OPT_ENABLE_TODAY_STATISTICS_ENTITIES,
                            default=self.options.get(
                                OPT_ENABLE_TODAY_STATISTICS_ENTITIES,
                                DEFAULT_ENABLE_TODAY_STATISTICS_ENTITIES,
                            ),
                        ): selector.selector({"boolean": {}}),
                        vol.Required(
                            OPT_ENABLE_ALTITUDE_ENTITY,
                            default=self.options.get(
                                OPT_ENABLE_ALTITUDE_ENTITY,
                                DEFAULT_ENABLE_ALTITUDE_ENTITY,
                            ),
                        ): selector.selector({"boolean": {}}),
                        vol.Required(
                            OPT_ENABLE_REVERSE_GEOCODING_ENTITY,
                            default=self.options.get(
                                OPT_ENABLE_REVERSE_GEOCODING_ENTITY,
                                DEFAULT_ENABLE_REVERSE_GEOCODING_ENTITY,
                            ),
                        ): selector.selector({"boolean": {}}),
                        vol.Optional(
                            OPT_EMAIL,
                            default=self.options.get(OPT_EMAIL, DEFAULT_STRING),
                        ): selector.selector({"text": {}}),
                    }
                ),
            ),
        )

    async def _update_options(self) -> FlowResult:
        return cast(
            "FlowResult", self.async_create_entry(title=NAME, data=self.options)
        )
