import { listTradeActivity } from "@/lib/actions/trade-activity";
import TradeActivityClient from "./TradeActivityClient";

export default async function TradeActivityPage() {
  const rows = await listTradeActivity();
  return <TradeActivityClient rows={rows} />;
}
