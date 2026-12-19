import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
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
}

registry.category("actions").add("pharma_launchpad", PharmaLaunchpad);
