import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { patch } from "@web/core/utils/patch";
import { browser } from "@web/core/browser/browser";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { FormViewDialog } from "@web/views/view_dialogs/form_view_dialog";
import { PharmaLaunchpad, PharmaHomeButton } from "@pharma_command_centre/launchpad/launchpad";

const STORE = "pharma_workspace_role";

// One screen per department: its queues on the left, the items in the middle, the selected item's key figures and
// actions on the right. Actions run in place; the full record opens in a dialog, so the user never leaves the queue.
export class PharmaWorkspace extends Component {
    static template = "pharma_workspace.Workspace";
    static components = { PharmaLaunchpad };
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.dialog = useService("dialog");
        this.notification = useService("notification");
        this.state = useState({
            data: null, role: null, queue: null, list: null, selected: null, busy: false, form: null,
        });
        onWillStart(() => this.loadRoles(true));
    }

    // ---------------------------------------------------------------- loading
    async loadRoles(first = false) {
        const data = await this.orm.call("pharma.workspace", "get_roles", []);
        this.state.data = data;
        if (first) {
            let saved = null;
            try {
                saved = browser.localStorage.getItem(STORE);
            } catch {
                saved = null;
            }
            const keys = data.roles.map((r) => r.key);
            this.state.role = keys.includes(saved) ? saved : data.overview ? "overview" : keys[0] || null;
            if (this.state.role && this.state.role !== "overview") {
                await this.pickQueue(this.firstQueue(this.state.role));
            }
        }
    }

    firstQueue(roleKey) {
        const role = this.state.data.roles.find((r) => r.key === roleKey);
        if (!role) {
            return null;
        }
        return (role.queues.find((q) => q.count) || role.queues[0]).key;
    }

    get currentRole() {
        return this.state.data.roles.find((r) => r.key === this.state.role);
    }

    async pickRole(key) {
        this.state.role = key;
        try {
            browser.localStorage.setItem(STORE, key);
        } catch {
            // storage can be unavailable; the choice then lasts for this page only
        }
        this.state.list = null;
        this.state.selected = null;
        if (key !== "overview") {
            await this.pickQueue(this.firstQueue(key));
        }
    }

    async pickQueue(key, keepSelection = false) {
        if (!key) {
            return;
        }
        const previous = keepSelection && this.state.selected ? this.state.selected.id : null;
        this.state.queue = key;
        this.state.form = null;
        this.state.list = await this.orm.call("pharma.workspace", "get_items", [key]);
        const items = this.state.list.items;
        this.state.selected = items.find((i) => i.id === previous) || items[0] || null;
    }

    select(item) {
        this.state.selected = item;
        this.state.form = null;
    }

    async refresh() {
        await this.loadRoles();
        if (this.state.role !== "overview") {
            await this.pickQueue(this.state.queue, true);
        }
    }

    // ---------------------------------------------------------------- actions
    startAction(act) {
        if (act.inputs.length) {
            const values = {};
            for (const input of act.inputs) {
                values[input.field] = "";
            }
            this.state.form = { act, values };
            return;
        }
        if (act.confirm) {
            this.dialog.add(ConfirmationDialog, {
                body: act.confirm,
                confirmLabel: act.label,
                confirm: () => this.run(act, {}),
                cancel: () => {},
            });
            return;
        }
        return this.run(act, {});
    }

    async run(act, values) {
        const item = this.state.selected;
        this.state.busy = true;
        try {
            const res = await this.orm.call("pharma.workspace", "run_action", [
                this.state.queue, item.id, act.method, values,
            ]);
            this.state.form = null;
            this.notification.add(`${act.label}: ${item.name}`, { type: "success" });
            if (res.action) {
                await this.action.doAction(res.action, { onClose: () => this.refresh() });
            }
            await this.refresh();
        } catch (error) {
            const message = error.data && error.data.message ? error.data.message : error.message;
            this.notification.add(message || String(error), { type: "danger", sticky: true });
        } finally {
            this.state.busy = false;
        }
    }

    cancelForm() {
        this.state.form = null;
    }

    submitForm(ev) {
        ev.preventDefault();
        return this.run(this.state.form.act, { ...this.state.form.values });
    }

    openRecord() {
        const item = this.state.selected;
        this.dialog.add(
            FormViewDialog,
            { resModel: this.state.list.model, resId: item.id, title: item.name, onRecordSaved: () => this.refresh() },
            { onClose: () => this.refresh() }
        );
    }
}

registry.category("actions").add("pharma_workspace", PharmaWorkspace);

// The home button in the top bar brings everyone back to their own workspace.
patch(PharmaHomeButton.prototype, {
    home() {
        this.action.doAction("pharma_workspace.action_pharma_workspace", { clearBreadcrumbs: true });
    },
});
