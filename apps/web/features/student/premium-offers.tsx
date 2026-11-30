"use client";
/** Formules Premium et paquet d’essais d’oral, payés par carte sur la page sécurisée de Stripe. */
import Link from "next/link";
import { useEffect, useState } from "react";
import { Button } from "../../components/ui/primitives";
import { Icon } from "../../components/app-shell/icons";
import { api } from "../../lib/student-api";

type Offer = { plan: string; name: string; amount: number; currency: string; days?: number; speaking_attempts: number };
const dollars = (cents: number) => `${(cents / 100).toLocaleString("fr-CA", { minimumFractionDigits: 2 })} $ US`;

/** Tout ce que chaque formule donne, en plus de sa durée et de ses tâches d’oral. */
const PREMIUM_ACCESS = [
  "Les 3 tâches de l’oral, chronométrées comme le jour de l’examen",
  "Correction de l’oral avec la transcription de vos réponses",
  "Examens TCF complets : les 4 épreuves enchaînées, avec bilan",
  "Compréhension orale et écrite : toutes les séries, avec corrigés",
  "Expression écrite corrigée par l’IA (jusqu’à 10 par jour)",
  "Score sur 699 et niveau NCLC estimés à chaque épreuve",
  "Suivi de progression et historique de vos corrections",
  "Un seul paiement, sans renouvellement automatique",
];

/** Formules Premium et paquet d’essais d’oral ; sans compte, les boutons mènent à l’inscription. */
export function PremiumOffers({ status, attemptsLeft, setMessage }: { status: "free" | "premium" | "expired" | null; attemptsLeft: number | null; setMessage: (value: string) => void }) {
  const active = status === "premium";
  const [offers, setOffers] = useState<Offer[] | null>(null);
  const [extra, setExtra] = useState<Offer | null>(null);
  const [available, setAvailable] = useState(true);
  const [paying, setPaying] = useState<string | null>(null);
  const [chosen, setChosen] = useState("1_mois");
  useEffect(() => {
    api<{ offers: Offer[]; extra: Offer; available: boolean }>("auth/billing/offers/").then(data => { setOffers(data.offers); setExtra(data.extra); setAvailable(data.available); }).catch(() => setOffers([]));
  }, []);
  async function pay(plan: string) {
    setPaying(plan); setMessage("");
    try { const { url } = await api<{ url: string }>("auth/billing/checkout/", "POST", { plan }); window.location.assign(url); }
    catch (e) { setMessage((e as Error).message); setPaying(null); }
  }
  if (!offers?.length) return offers ? <p className="student-hint">Les tarifs sont momentanément indisponibles. Réessayez dans un instant.</p> : <p className="student-hint">Chargement des tarifs…</p>;
  const title = { premium: "Prolonger ou augmenter mon Premium", expired: "Renouveler mon Premium", free: "Passer au Premium" }[status ?? "free"];
  const buy = (offer: Offer, label: string, primary: boolean) => status === null
    ? <Link className={`button ${primary ? "button-primary" : "button-secondary"}`} href="/etudiant/compte#inscription">Créer mon compte pour payer</Link>
    : <Button variant={primary ? "primary" : "secondary"} loading={paying === offer.plan} disabled={!available || paying !== null} onClick={() => pay(offer.plan)}>{label}<span className="sr-only"> pour {offer.name}</span></Button>;
  return <>
    <section className="premium-offers" aria-labelledby="formules-titre">
      <h3 id="formules-titre">{title}</h3>
      <p className="student-hint">Paiement unique par carte de crédit, en dollars américains, sur la page sécurisée de Stripe. Rien ne se renouvelle automatiquement.{active ? " Une nouvelle formule s’ajoute à la fin de votre Premium en cours, avec ses propres essais d’oral." : ""}</p>
      <div className="premium-grid">{offers.map(offer => <article key={offer.plan} className="premium-offer" data-featured={offer.plan === chosen || undefined}
        onClick={() => setChosen(offer.plan)} onFocusCapture={() => setChosen(offer.plan)}>
        {offer.plan === "1_mois" && <span className="plan-badge">Le plus choisi</span>}
        <h4>{offer.name}</h4>
        <p className="premium-price">{dollars(offer.amount)}</p>
        <ul>
          <li><Icon name="check" size={14} /><strong>{offer.days} jours d’accès Premium</strong></li>
          <li><Icon name="check" size={14} /><strong>{offer.speaking_attempts} tâches d’oral avec l’examinateur IA</strong></li>
          {PREMIUM_ACCESS.map(item => <li key={item}><Icon name="check" size={14} />{item}</li>)}
        </ul>
        {buy(offer, `Payer ${dollars(offer.amount)}`, offer.plan === chosen)}
      </article>)}</div>
      {!available && <p className="student-hint">Le paiement en ligne ouvre très bientôt.</p>}
    </section>
    {active && extra && <section id="essais" className="premium-extra anchor-target" data-empty={attemptsLeft === 0 || undefined} aria-labelledby="essais-titre">
      <div><h3 id="essais-titre">{attemptsLeft === 0 ? "Vous n’avez plus d’essais d’oral" : "Besoin de plus d’essais d’oral ?"}</h3>
        <p className="student-hint">{extra.speaking_attempts} essais de plus pour {dollars(extra.amount)} : sans date limite, ils servent après ceux de votre formule, tant que votre Premium est actif.</p></div>
      {buy(extra, `Acheter ${extra.speaking_attempts} essais · ${dollars(extra.amount)}`, attemptsLeft === 0)}
    </section>}
  </>;
}
