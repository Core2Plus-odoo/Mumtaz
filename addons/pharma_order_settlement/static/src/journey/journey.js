import { Component } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

// Process bar on the order and parcel screens: where the order stands, each step a link to its records.
export class PharmaJourney extends Component {
    static template = "pharma_order_settlement.Journey";
    static props = { ...standardFieldProps };

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
    }

    get journey() {
        return this.props.record.data[this.props.name] || null;
    }

    async open(step) {
        const action = await this.orm.call("sale.order", "action_pharma_journey_open", [[this.journey.order_id], step.key]);
        if (action) {
            this.action.doAction(action);
        }
    }
}

registry.category("fields").add("pharma_journey", { component: PharmaJourney, supportedTypes: ["json"] });
