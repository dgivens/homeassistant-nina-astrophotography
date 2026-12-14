"""The fix flows of the integration's repairs."""

from homeassistant.components.automation.helpers import async_get_blueprints
from homeassistant.components.repairs import RepairsFlow, RepairsFlowResult
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
import voluptuous as vol

from .blueprint_sync import UNUSED, blueprint_in_use


class DeleteRetiredBlueprintFlow(RepairsFlow):
    """Delete a retired blueprint once the user confirms it."""

    def __init__(self, path: str) -> None:
        self._path = path

    async def async_step_init(
        self, user_input: dict[str, str] | None = None
    ) -> RepairsFlowResult:
        return await self.async_step_confirm()

    async def async_step_confirm(
        self, user_input: dict[str, str] | None = None
    ) -> RepairsFlowResult:
        placeholders = {"blueprint": self._path}
        if user_input is None:
            return self.async_show_form(
                step_id="confirm",
                # Home Assistant 2026.10 annotates a schema as probatio's, which
                # stands in for voluptuous at runtime; 2026.9 imports only
                # voluptuous.
                data_schema=vol.Schema({}),  # pyright: ignore[reportArgumentType]
                description_placeholders=placeholders,
            )
        # Checked again here, since an automation may have taken the
        # blueprint up since the repair was raised. Home Assistant's own check
        # in the delete compares paths exactly as an automation spells them.
        if blueprint_in_use(self.hass, self._path):
            return self.async_abort(
                reason="blueprint_in_use", description_placeholders=placeholders
            )
        try:
            await async_get_blueprints(self.hass).async_remove_blueprint(self._path)
        except FileNotFoundError:
            pass  # already deleted, which is what was asked
        except HomeAssistantError:
            return self.async_abort(
                reason="blueprint_in_use", description_placeholders=placeholders
            )
        except OSError as err:
            return self.async_abort(
                reason="cannot_delete",
                description_placeholders={**placeholders, "error": str(err)},
            )
        return self.async_create_entry(data={})


async def async_create_fix_flow(
    hass: HomeAssistant,
    issue_id: str,
    data: dict[str, str | int | float | None] | None,
) -> RepairsFlow:
    """Create the fix flow for a fixable repair."""
    if issue_id.startswith(f"{UNUSED}_") and data:
        path = data.get("path")
        if isinstance(path, str):
            return DeleteRetiredBlueprintFlow(path)
    raise ValueError(f"No fix flow for repair {issue_id}")
