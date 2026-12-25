"use client";
import { Field, TextArea } from "@/components/ui/Field";
import { Empty, Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { t } from "@/lib/i18n";
import { useAction, useData } from "@/lib/use";

export default function Support() {
  const tickets = useData<any[]>("/support/tickets");
  const notice = useData<any>("/support/notice");
  const action = useAction();
  return (
    <>
      <h1>{t("nav.support")}</h1>
      {notice.data?.support_email && <p>You can also write to {notice.data.support_email}.</p>}
      {(tickets.error || action.error) && <Problem text={(tickets.error || action.error)!} />}
      <form className="card stack" onSubmit={action.submit(async (v, form) => {
        await api("/support/tickets", { body: v });
        (document.getElementById("new-ticket") as HTMLFormElement).reset();
        await tickets.reload();
      })} id="new-ticket">
        <Field label="What is it about?" name="subject" required minLength={3} maxLength={200} />
        <TextArea label="Tell us what happened" name="message" required maxLength={4000} />
        <button disabled={action.busy}>Ask for help</button>
      </form>
      {tickets.data && !tickets.data.length && <Empty text="No questions yet" />}
      {tickets.data?.map((ticket) => <section key={ticket.id} className="card stack">
        <h2>{ticket.subject}</h2>
        <p>{ticket.status}</p>
        {ticket.messages.map((m: any, i: number) => <p key={i}>
          <strong>{m.from === "you" ? "You" : "Support"}</strong> · {new Date(m.at).toLocaleString()}<br />{m.text}</p>)}
        {ticket.status !== "closed" && <form className="stack" onSubmit={action.submit(async (v, form) => {
          await api(`/support/tickets/${ticket.id}/reply`, { body: { message: v.message, close: !!v.close } });
          await tickets.reload();
        })}>
          <TextArea label={`Add to ${ticket.subject}`} name="message" required maxLength={4000} />
          <label className="check"><input type="checkbox" name="close" />This is sorted now</label>
          <button className="secondary" disabled={action.busy}>Send</button>
        </form>}
      </section>)}
    </>
  );
}
