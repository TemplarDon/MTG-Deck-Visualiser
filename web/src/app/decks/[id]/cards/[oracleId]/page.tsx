"use client";

import { useParams } from "next/navigation";
import { CardInsight } from "@/components/insight/CardInsight";

/** Card insight at /decks/[id]/cards/[oracleId]: read-only view of one card in one deck. */
export default function CardInsightPage() {
  const params = useParams<{ id: string; oracleId: string }>();
  return <CardInsight deckId={Number(params.id)} oracleId={params.oracleId} />;
}
