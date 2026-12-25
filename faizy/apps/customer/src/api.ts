// Client for the Faizy ERP (Odoo). The app has no backend of its own:
// every call goes to the same JSON routes the web portal uses
// (faizy_website/controllers/api.py). Auth is Odoo's session cookie.

import type { DeliveryRules } from "./delivery";
import type { Pending, Saved } from "./attach";
import type { Occasion, OccasionKind } from "./occasions";
import type { Places } from "./places";

export type FetchLike = (url: string, init?: RequestInit) => Promise<Response>;

export type ApiConfig = { baseUrl: string; db: string; fetchImpl?: FetchLike };

export class ApiError extends Error {
  status: number;
  code: string;
  fields: Record<string, string>;
  constructor(status: number, code: string, fields: Record<string, string> = {}) {
    super(code);
    this.status = status;
    this.code = code;
    this.fields = fields;
  }
}

export type FamilyMember = {
  id: number; name: string; relationship: string; relationship_label: string | null;
  city: string | null; fmb_id: string; app_access?: "none" | "invited" | "active"; latitude?: number | null; longitude?: number | null;
};
export type OrderSummary = {
  id: number; name: string; title: string; state: string; state_label: string | null;
  is_urgent: boolean; family_member: string | null; created_at: string | null; service?: string | null;
  place?: string | null; video_call?: boolean; repeat?: "weekly" | "monthly" | null;
  delivery_window?: string | null; urgent_delivery?: "requested" | "accepted" | "declined" | null;
};
export type OrderDetail = OrderSummary & {
  service: string; city: string | null; worker_name: string | null; description: string | null;
  proof_image_url: string | null; receipt_image_url: string | null; scheduled_date: string | null;
  latitude?: number | null; longitude?: number | null;
  /** What the customer added to the request. Missing on an older server. */
  attachments?: Saved[]; can_attach?: boolean;
  /** True only while nobody has been given the job. */
  can_cancel?: boolean;
  /** True until the cut-off the day before a delivery, while nobody has the job. */
  can_reschedule?: boolean; urgent_delivery_charge?: number | null;
};
export type Home = {
  partner: { id: number; name: string; first_name: string };
  needs_plan: boolean; family: FamilyMember[]; open_count: number; order_count: number;
  free_activities?: number; subscription?: Subscription;
  recent_orders: OrderSummary[];
  wa_new_task: string | null; wa_add_member: string | null; wa_change_plan: string | null;
  cities?: string[]; cities_soon?: string[];
  household?: { is_owner: boolean; owner_name: string };
  profile?: { progress: number; rewarded: boolean; reward_credits: number };
  /** False until this person has been shown the app tour. Missing on an older server. */
  tour_seen?: boolean;
};
export type Plan = {
  id: number; code: string; name: string; description: string | null; features: string[];
  prices: { currency: string; amount: number }[] | null;
  /** Care Credits in a month; null while prices are not public. */
  credits?: number | null;
};
export type PayDetails = {
  ready: boolean;
  easypaisa: { number: string; title: string } | null;
  bank: { bank: string; title: string; iban: string } | null;
};
export type PlanPayment = {
  id: number; reference: string; plan: string; amount: number; currency: string;
  state: "awaiting" | "submitted" | "confirmed" | "rejected" | "cancelled"; reject_reason: string | null;
};
export type Subscription = {
  id: number; plan: string; state: string; activities_used: number; activities_included: number;
  activities_remaining: number; period_end: string | null;
} | null;
export type Profile = {
  name: string; email: string; phone: string | null; country: string | null; subscription: Subscription;
  phones?: { id: number; phone: string; label: string | null }[];
  payment?: PayDetails; pending_payment?: PlanPayment | null;
  household?: { is_owner: boolean; owner_name: string };
  free_activities: number; plans: Plan[]; prices_public: boolean; wa_change_plan: string | null;
  wallet: Wallet;
};
export type Wallet = {
  balance: number; currency: string;
  lines: { date: string | null; type: string; amount: number; currency: string; reference: string | null }[];
};
export type CareNeed = "lives_alone" | "mobility" | "medicines" | "hospital_visits" | "memory" | "companionship";
export const CARE_NEEDS: CareNeed[] = ["lives_alone", "mobility", "medicines", "hospital_visits", "memory", "companionship"];
export const RELATIONSHIPS = ["mother", "father", "grandparent", "spouse", "sibling", "child", "self", "other"] as const;
export type NewMember = {
  name: string; relationship: string; city: string; phone?: string; email?: string;
  latitude?: number; longitude?: number;
  care_needs?: CareNeed[]; care_notes?: string; care_consent?: boolean;
};
/** `needs_delivery`: a rider goes out, so it is booked for a day and a window. Missing on an older server. */
export type Service = { id: number; name: string; description: string | null; needs_delivery?: boolean };
export type Category = { id: number; name: string; services: Service[] };
export type RequestOptions = { needs_plan: boolean; categories: Category[]; family: FamilyMember[]; cities?: string[]; cities_soon?: string[]; delivery?: DeliveryRules };
export type NewRequest = {
  service_id: number; family_member_id?: number; city: string; description: string;
  scheduled_date?: string; urgent?: boolean; privacy_mode?: boolean; client_request_id: string; delivery_aware?: boolean;
  /** For a delivery: the window with its day, or a request for urgent delivery instead. */
  delivery_window?: string; urgent_delivery?: boolean;
  latitude?: number; longitude?: number; save_location?: boolean;
  place_id?: number; video_call?: boolean; repeat?: "weekly" | "monthly";
};
export type Schedule = {
  id: number; title: string; service: string | null; family_member: string | null; place: string | null;
  repeat: "weekly" | "monthly" | null; status: "active" | "pending"; next_date: string | null;
};
export type AboutOption = { id: number; name: string; icon: string | null; picked: boolean };
export type SavedPlace = {
  id: number; kind: "grave" | "property" | "home" | "other"; name: string; locality: string | null;
  city: string; notes: string | null; latitude: number | null; longitude: number | null;
};
export type About = {
  progress: number; reward_credits: number; rewarded: boolean;
  country_code: string | null; country: string | null; city: string | null;
  profession: string | null; professions: { code: string; name: string }[];
  has_property: "yes" | "no" | null; cares_for: AboutOption[]; interests: AboutOption[];
  for_you: { id: number; name: string; description: string | null }[];
  places: SavedPlace[];
};
export type AboutAnswers = {
  country_code?: string; city?: string; profession?: string; has_property?: "yes" | "no";
  cares_for?: number[]; interests?: number[];
};
export type NewPlace = {
  kind: SavedPlace["kind"]; name: string; locality?: string; notes?: string; city: string;
  latitude?: number; longitude?: number;
};
export type FoundPlace = { name: string; detail: string; latitude: number; longitude: number };
export type SignUp = { name: string; phone: string; email: string; password: string; code: string; wa_code?: string; country_code?: string };

export function createApi(config: ApiConfig) {
  const doFetch: FetchLike = config.fetchImpl ?? ((url, init) => fetch(url, init));
  const base = config.baseUrl.replace(/\/+$/, "");

  async function call<T>(path: string, body?: unknown): Promise<T> {
    let response: Response;
    try {
      response = await doFetch(base + path, {
        method: body === undefined ? "GET" : "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        credentials: "include",
        body: body === undefined ? undefined : JSON.stringify(body),
      });
    } catch {
      throw new ApiError(0, "network");
    }
    const text = await response.text();
    let data: any = null;
    try { data = text ? JSON.parse(text) : null; } catch { data = null; }
    if (!response.ok || data === null) {
      // An expired session answers with a redirect to the HTML login page.
      if (response.ok && data === null) throw new ApiError(401, "signed_out");
      if (data && data.needs_plan) throw new ApiError(402, "needs_plan");
      throw new ApiError(response.status, (data && data.error) || "server", (data && data.errors) || {});
    }
    return data as T;
  }

  /** Send one photo, voice note or file to a request the customer already sent. */
  async function attach(orderId: number, item: Pending): Promise<Saved> {
    const form = new FormData();
    form.append("kind", item.kind);
    // React Native sends a file from the phone when given its address like this.
    form.append("file", { uri: item.uri, name: item.name, type: item.mime } as unknown as Blob);
    let response: Response;
    try {
      response = await doFetch(base + "/api/care/orders/" + orderId + "/attachments", {
        method: "POST", headers: { Accept: "application/json", "X-Faizy-App": "1" }, credentials: "include", body: form,
      });
    } catch {
      throw new ApiError(0, "network");
    }
    let data: any = null;
    try { data = JSON.parse(await response.text()); } catch { data = null; }
    if (!response.ok || !data || !data.attachment) throw new ApiError(response.status, (data && data.error) || "server", (data && data.errors) || {});
    return data.attachment as Saved;
  }

  return {
    attach,
    cancelOrder: (id: number) =>
      call<{ ok: true; credit_to_return: boolean; order: OrderDetail }>("/api/care/orders/" + id + "/cancel", {}),
    /** Emails a one-time code; sign-up needs it. Always answers ok, even for an email already on file. */
    signUpCode: (email: string) => call<{ ok: true }>("/api/care/signup/code", { email }),
    /** Sends a second code to the WhatsApp number, when the server asks for one. `required: false` means it does not. */
    signUpWhatsappCode: (phone: string) =>
      call<{ ok: true; required: boolean }>("/api/care/signup/whatsapp-code", { phone }),
    /** Emails a code to set a new password. Always answers ok, whoever the email belongs to. */
    passwordCode: (email: string) => call<{ ok: true }>("/api/care/password/code", { email }),
    passwordReset: (values: { email: string; code: string; password: string }) =>
      call<{ ok: true }>("/api/care/password/reset", values),
    signUp: (values: SignUp) =>
      call<{ ok: true; joined_family?: boolean; family_of?: string | null }>("/api/care/signup", values),

    async signIn(email: string, password: string): Promise<void> {
      const data = await call<any>("/web/session/authenticate", {
        jsonrpc: "2.0",
        params: { db: config.db, login: email.trim().toLowerCase(), password },
      });
      if (data.error || !data.result || !data.result.uid) throw new ApiError(401, "bad_login");
    },

    async signOut(): Promise<void> {
      try { await call<any>("/web/session/destroy", { jsonrpc: "2.0", params: {} }); } catch { /* already out */ }
    },

    home: () => call<Home>("/api/care/home"),
    orders: (page = 1) => call<{ orders: OrderSummary[] }>("/api/care/orders?page=" + page),
    order: (id: number) => call<OrderDetail>("/api/care/orders/" + id),
    rescheduleOrder: (id: number, scheduled_date: string, delivery_window: string) =>
      call<{ ok: true; order: OrderDetail }>("/api/care/orders/" + id + "/reschedule", { scheduled_date, delivery_window }),
    places: () => call<Places>("/api/care/places"),
    schedules: () => call<{ schedules: Schedule[] }>("/api/care/schedules"),
    requestOptions: () => call<RequestOptions>("/api/care/request/options"),
    assistantToken: () => call<{ ok: true; token: string; customer: { first_name: string } }>("/api/care/assistant/token", {}),
    addFamily: (values: NewMember) =>
      call<{ ok: true; member: FamilyMember; invited?: boolean | null }>("/api/care/family", values),
    /** Owner only: saves the email on the member and emails them how to join this family. */
    inviteFamily: (id: number, email: string) =>
      call<{ ok: true; member: FamilyMember }>("/api/care/family/" + id + "/invite", { email }),
    revokeFamily: (id: number) => call<{ ok: true; member: FamilyMember }>("/api/care/family/" + id + "/revoke", {}),
    profile: () => call<Profile>("/api/care/profile"),
    /** The optional "about you" answers; a complete set earns free Care Credits once. */
    about: () => call<About>("/api/care/about"),
    saveAbout: (values: AboutAnswers) =>
      call<{ ok: true; earned_credits: number; about: About }>("/api/care/about", values),
    addPlace: (values: NewPlace) => call<{ ok: true; place: SavedPlace }>("/api/care/about/places", values),
    deletePlace: (id: number) => call<{ ok: true }>("/api/care/about/places/" + id + "/delete", {}),
    /** Special occasions the family asked Faizy to remember. */
    dates: () => call<{ dates: Occasion[]; max: number }>("/api/care/dates"),
    addDate: (values: { kind: OccasionKind; name: string; date: string; family_member_id?: number }) =>
      call<{ ok: true; id: number; date: Occasion }>("/api/care/about/dates", values),
    deleteDate: (id: number) => call<{ ok: true }>("/api/care/about/dates/" + id + "/delete", {}),
    deleteAccount: (password: string) => call<{ ok: true }>("/api/care/account/delete", { password }),
    saveProfile: (values: { name?: string; phone?: string }) => call<{ ok: true }>("/api/care/profile", values),
    geoSearch: (q: string, near: { lat: number; lng: number }) =>
      call<{ ok: true; places: FoundPlace[] }>("/api/care/geo/search", { q, near_lat: near.lat, near_lng: near.lng }),
    choosePlan: (plan_id: number) => call<{ ok: true; payment: PlanPayment; details: PayDetails }>("/api/care/plan/choose", { plan_id }),
    paymentPaid: (id: number, method: "easypaisa" | "bank", transaction_ref: string) =>
      call<{ ok: true; payment: PlanPayment }>("/api/care/payment/" + id + "/paid", { method, transaction_ref }),
    paymentCancel: (id: number) => call<{ ok: true }>("/api/care/payment/" + id + "/cancel", {}),
    tourSeen: () => call<{ ok: true }>("/api/care/tour/seen", {}),
    addPhone: (phone: string) => call<{ ok: true }>("/api/care/profile/phones", { phone }),
    deletePhone: (id: number) => call<{ ok: true }>("/api/care/profile/phones/" + id + "/delete", {}),
    wish: (wish: string, city: string | undefined, source: "assistant" | "app") =>
      call<{ ok: true }>("/api/care/wish", { wish, source, ...(city ? { city } : {}) }),
    createRequest: (values: NewRequest) => call<{ ok: true; order: OrderSummary }>("/api/care/request", values),
  };
}

export type Api = ReturnType<typeof createApi>;
