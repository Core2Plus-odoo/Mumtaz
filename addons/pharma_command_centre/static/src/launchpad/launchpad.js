import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { useService } from "@web/core/utils/hooks";

export class PharmaLaunchpad extends Component {
    static template = "pharma_command_centre.Launchpad";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.state = useState({ data: null, step: null });
        onWillStart(() => this.load());
    }

    async load() {
        this.state.data = await this.orm.call("pharma.launchpad", "get_data", []);
    }

    get steps() {
        const steps = this.state.data.steps;
        return this.state.step ? steps.filter((s) => s.key === this.state.step) : steps;
    }

    get totalWaiting() {
        return this.state.data.attention.reduce((sum, line) => sum + line.count, 0);
    }

    pick(key) {
        this.state.step = this.state.step === key ? null : key;
    }

    open(action) {
        this.action.doAction(action);
    }

    openScreen(xmlid) {
        this.action.doAction(xmlid);
    }
}

registry.category("actions").add("pharma_launchpad", PharmaLaunchpad);

// Home button on every screen: one click back to the launchpad, for the people who work from it.
export class PharmaHomeButton extends Component {
    static template = "pharma_command_centre.HomeButton";
    static props = ["*"];

    setup() {
        this.action = useService("action");
        this.state = useState({ show: false });
        onWillStart(async () => {
            this.state.show = await user.hasGroup("pharma_core.group_pharma_user");
        });
    }

    home() {
        this.action.doAction("pharma_command_centre.action_pharma_launchpad", { clearBreadcrumbs: true });
    }
}

registry.category("systray").add("pharma_command_centre.home", { Component: PharmaHomeButton }, { sequence: 1 });
