import Link from "next/link";
import { Logo } from "@/components/brand";
import { VitalTrace } from "@/components/landing/vital-trace";
import { ThemeToggle } from "@/components/theme-toggle";
import { Button } from "@/components/ui/button";

const capabilities: { title: string; body: string }[] = [
  {
    title: "Vital-sign and activity monitoring",
    body: "Record measurements by hand, import CSV files or stream simulated device data. Every value shows where it came from: measured, entered, simulated or estimated.",
  },
  {
    title: "Movement and fall-like event detection",
    body: "Machine-learning models trained on public research datasets classify everyday activity and flag fall-like patterns for a person to verify. Model accuracy is published, not assumed.",
  },
  {
    title: "Unusual-change alerts",
    body: "Statistical and learned anomaly detection compares new readings with your own history and explains which values moved and by how much.",
  },
  {
    title: "Answers grounded in documents",
    body: "Ask questions about uploaded guidelines, papers or your own reports. Answers quote the source, cite the page, and say so when the evidence is not there.",
  },
  {
    title: "A care team you control",
    body: "Patients decide which caregivers and clinicians can see their data, and can withdraw access at any time. Every access is logged.",
  },
  {
    title: "Reports you can hand to a clinician",
    body: "Daily, weekly and monthly summaries with the data period, sources and generation time stated on every page.",
  },
];

export default function LandingPage() {
  return (
    <div className="min-h-dvh">
      <header className="mx-auto flex max-w-6xl items-center justify-between px-6 py-5">
        <Logo />
        <nav className="flex items-center gap-2" aria-label="Account">
          <ThemeToggle className="hover:bg-surface" />
          <Button asChild variant="ghost" size="sm">
            <Link href="/login">Sign in</Link>
          </Button>
          <Button asChild size="sm">
            <Link href="/register">Create account</Link>
          </Button>
        </nav>
      </header>

      <main>
        <section className="mx-auto max-w-6xl px-6 pt-14 pb-10 sm:pt-20">
          <h1 className="max-w-4xl text-4xl leading-[1.05] font-medium tracking-tight sm:text-6xl xl:text-7xl">
            Know what changed in your health data, and why it matters to ask.
          </h1>
          <p className="mt-6 max-w-2xl text-lg leading-relaxed text-muted">
            HealthMax AI watches vital signs and activity over time, points out unusual changes, and answers questions
            from trusted documents with citations. It supports the conversation with your clinician. It does not
            replace it.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Button asChild size="lg">
              <Link href="/register">Create an account</Link>
            </Button>
            <Button asChild size="lg" variant="secondary">
              <Link href="/login">Sign in</Link>
            </Button>
          </div>
        </section>

        <section className="mx-auto max-w-6xl px-6 text-fg" aria-label="Illustration">
          <div className="rounded-3xl border border-line bg-bg p-6 shadow-card sm:p-10">
          <VitalTrace />
          </div>
        </section>

        <section className="mx-auto max-w-6xl px-6 py-20" aria-labelledby="capabilities">
          <h2 id="capabilities" className="font-display text-3xl font-medium tracking-tight">
            What the platform does
          </h2>
          <dl className="mt-10 grid gap-x-16 gap-y-10 md:grid-cols-2">
            {capabilities.map((c) => (
              <div key={c.title} className="border-t border-line pt-5">
                <dt className="font-display text-lg font-medium">{c.title}</dt>
                <dd className="mt-2 max-w-prose leading-relaxed text-muted">{c.body}</dd>
              </div>
            ))}
          </dl>
        </section>

        <section className="mx-auto max-w-6xl px-6 pb-6">
          <div className="grid gap-10 rounded-3xl bg-brand px-8 py-14 text-brand-fg/80 md:grid-cols-[1fr_1.4fr] md:px-12">
            <h2 className="font-display text-3xl font-medium tracking-tight text-brand-fg">What HealthMax AI will not do</h2>
            <ul className="grid gap-4 leading-relaxed">
              <li>It will not diagnose a condition, prescribe medication or change a treatment plan.</li>
              <li>It will not present a model estimate as a confirmed event. Fall-like events wait for a person to verify them.</li>
              <li>It will not contact emergency services on its own. If you think you are having an emergency, call your local emergency number now.</li>
              <li>It will not send your records to an outside AI provider unless you have consented to it.</li>
            </ul>
          </div>
        </section>
      </main>

      <footer className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-6 py-8 text-sm text-muted">
        <span>HealthMax AI is a research and decision-support project. It has not been clinically validated.</span>
        <Link href="/login" className="hover:text-fg">
          Sign in
        </Link>
      </footer>
    </div>
  );
}
