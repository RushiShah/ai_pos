import { SetPassword } from "@/components/ui/SetPassword";

export default function Page() {
  return <SetPassword title="auth.choosePassword" endpoint="/auth/reset-password" />;
}
