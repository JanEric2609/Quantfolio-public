import { rememberPickedLanguage } from "../lib/langChoice";
import { useEffect, useRef, useState } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { KeyRound } from "lucide-react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { zodResolver } from "../lib/zodResolver";
import { api, type AuthMeResponse } from "../lib/api";
import { credentialToJSON, prepareRequestOptions } from "../lib/webauthn";
import { Button } from "../components/ui/button";
import { Input } from "../components/ui/input";
import { Form, FormField, FormItem, FormLabel, FormControl, FormMessage } from "../components/ui/form";
import { Accordion, AccordionItem, AccordionTrigger, AccordionContent } from "../components/ui/accordion";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "../components/ui/card";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription } from "../components/ui/dialog";
import { toast } from "sonner";
import { useTx } from "../lib/pageText";
import { useUiStore } from "../lib/store";

const makeLoginSchema = (tx: (en: string) => string) =>
  z.object({
    username: z.string().min(1, tx("Username required")),
    password: z.string().min(1, tx("Password required")),
  });

const registerSchema = z.object({
  username: z.string().min(2, "At least 2 characters").max(80),
  password: z.string().min(8, "At least 8 characters"),
  confirm: z.string().min(1, "Please confirm password"),
  setup_token: z.string().trim().min(1, "Enter the setup token from the server log"),
}).refine((d) => d.password === d.confirm, {
  message: "Passwords do not match",
  path: ["confirm"],
});

const resetSchema = z.object({
  username: z.string().min(2, "Username required"),
  reset_token: z.string().min(1, "Reset token required"),
  new_password: z.string().min(8, "At least 8 characters"),
});

type LoginFormValues = z.infer<ReturnType<typeof makeLoginSchema>>;
type RegisterFormValues = z.infer<typeof registerSchema>;
type ResetFormValues = z.infer<typeof resetSchema>;

export function LoginPage() {
  const queryClient = useQueryClient();
  const tx = useTx();
  const lang = useUiStore((s) => s.lang);
  const setLang = useUiStore((s) => s.setLang);
  const navigate = useNavigate();
  const [resetOpen, setResetOpen] = useState(false);

  const { data: authStatus } = useQuery({
    queryKey: ["auth-status"],
    queryFn: () => api<{ initialized: boolean }>("/api/auth/status"),
    retry: false,
  });

  // If the user already has a valid session, redirect them into the app.
  const { isSuccess: alreadyLoggedIn } = useQuery({
    queryKey: ["me"],
    queryFn: () => api<AuthMeResponse>("/api/auth/me"),
    retry: false,
  });

  const loginForm = useForm<LoginFormValues>({
    resolver: zodResolver(makeLoginSchema(tx)),
    defaultValues: { username: "", password: "" },
  });

  const registerForm = useForm<RegisterFormValues>({
    resolver: zodResolver(registerSchema),
    defaultValues: { username: "", password: "", confirm: "", setup_token: "" },
  });

  const resetForm = useForm<ResetFormValues>({
    resolver: zodResolver(resetSchema),
    defaultValues: { username: "", reset_token: "", new_password: "" },
  });

  const passwordLogin = useMutation({
    mutationFn: (data: LoginFormValues) =>
      api("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({ username: data.username, password: data.password }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["me"] });
      toast.success(tx("Signed in successfully"));
      navigate("/", { replace: true });
    },
    onError: (err) => {
      toast.error(tx(err.message || "Sign in failed"));
    },
  });

  const register = useMutation({
    mutationFn: (data: RegisterFormValues) =>
      api("/api/auth/register", {
        method: "POST",
        body: JSON.stringify({ username: data.username, password: data.password, setup_token: data.setup_token.trim() }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["me"] });
      queryClient.invalidateQueries({ queryKey: ["auth-status"] });
      toast.success(tx("Account created. Welcome!"));
      navigate("/", { replace: true });
    },
    onError: (err) => {
      toast.error(err.message || tx("Registration failed"));
    },
  });

  // One sign-in routine for both paths: the button (explicit) and the browser's autofill list
  // (conditional, silent). Two mutations so a silent request never shows the button as busy.
  const autofillAbort = useRef<AbortController | null>(null);
  const signInWithPasskey = async (conditional?: AbortSignal) => {
    if (!window.PublicKeyCredential) throw new Error("This browser does not support passkeys.");
    const options = await api<any>("/api/auth/passkey/authenticate/options", {
      method: "POST",
      body: JSON.stringify({}),
    });
    const credential = await navigator.credentials.get({
      publicKey: prepareRequestOptions(options),
      ...(conditional ? { mediation: "conditional" as CredentialMediationRequirement, signal: conditional } : {}),
    });
    if (!credential) throw new Error("Passkey authentication cancelled");
    const credentialJson = credentialToJSON(credential);
    return api("/api/auth/passkey/authenticate/verify", {
      method: "POST",
      body: JSON.stringify({
        credential_id: credentialJson.id,
        challenge: options.challenge,
        credential: credentialJson,
      }),
    });
  };
  const passkeyOutcome = {
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["me"] });
      toast.success(tx("Signed in with passkey"));
      navigate("/", { replace: true });
    },
    onError: (err: Error, silent: boolean) => {
      // The browser's own refusals (aborted, dismissed, not supported) carry a DOMException name.
      // A silent request hits them all the time and nobody asked for it: not an error.
      const fromBrowser = ["AbortError", "NotAllowedError", "NotSupportedError", "SecurityError", "InvalidStateError", "UnknownError"].includes(err.name);
      if (silent && fromBrowser) return;
      // Their wording is English and technical, so say it in plain words instead.
      if (err.name === "NotAllowedError") toast.error(tx("Passkey sign-in was cancelled. Try again, or sign in with your password."));
      else if (fromBrowser) toast.error(tx("Fingerprint or face sign-in did not work here. Please sign in with your password."));
      else toast.error(tx(err.message || "Passkey sign in failed"));
    },
  };
  const passkeyLogin = useMutation({
    mutationFn: () => {
      autofillAbort.current?.abort(); // the browser allows one pending request at a time
      return signInWithPasskey();
    },
    onSuccess: passkeyOutcome.onSuccess,
    onError: (err) => passkeyOutcome.onError(err, false),
  });
  const passkeyAutofill = useMutation({
    mutationFn: (signal: AbortSignal) => signInWithPasskey(signal),
    onSuccess: passkeyOutcome.onSuccess,
    onError: (err) => passkeyOutcome.onError(err, true),
  });

  // Conditional UI: the browser offers saved passkeys in the username field's autofill list.
  const { mutate: startAutofill } = passkeyAutofill;
  useEffect(() => {
    const controller = new AbortController();
    autofillAbort.current = controller;
    const pk = window.PublicKeyCredential as (typeof PublicKeyCredential & { isConditionalMediationAvailable?: () => Promise<boolean> }) | undefined;
    void pk?.isConditionalMediationAvailable?.().then((ok) => {
      if (ok && !controller.signal.aborted) startAutofill(controller.signal);
    });
    return () => controller.abort();
  }, [startAutofill]);

  const [tokenMinted, setTokenMinted] = useState(false);

  const passwordResetRequest = useMutation({
    mutationFn: (data: { username: string; owner_token: string }) =>
      api<{ message: string; reset_token: string }>("/api/auth/password-reset/request", {
        method: "POST",
        body: JSON.stringify(data),
      }),
    onSuccess: (data) => {
      toast.success(tx("Token minted. Now set your new password."));
      resetForm.setValue("reset_token", data.reset_token);
      setTokenMinted(true);
    },
    onError: (err) => {
      toast.error(err.message || tx("Password reset request failed"));
    },
  });

  const passwordReset = useMutation({
    mutationFn: (data: ResetFormValues) =>
      api("/api/auth/password-reset", {
        method: "POST",
        body: JSON.stringify({ username: data.username, reset_token: data.reset_token, new_password: data.new_password }),
      }),
    onSuccess: () => {
      toast.success(tx("Password reset. Sign in with the new password."));
      loginForm.setValue("username", resetForm.getValues("username"));
      resetForm.reset();
      setResetOpen(false);
      setTokenMinted(false);
    },
    onError: (err) => {
      toast.error(err.message || tx("Password reset failed"));
    },
  });

  const initialized = authStatus?.initialized;

  // All hooks above run unconditionally; only redirect after they're declared.
  if (alreadyLoggedIn) {
    return <Navigate to="/" replace />;
  }

  return (
    <main className="min-h-screen bg-gradient-to-br from-bg to-surface flex items-center justify-center p-4">
      <Card className="w-full max-w-md">
        <CardHeader className="space-y-1">
          <button
            type="button"
            className="min-h-11 min-w-11 self-end rounded-md border border-border px-3 text-sm"
            aria-label={lang === "de" ? "Switch language to English" : "Sprache auf Deutsch umstellen"}
            onClick={() => {
              const next = lang === "de" ? "en" : "de";
              setLang(next);
              rememberPickedLanguage(next);
            }}
          >
            {lang === "de" ? "EN" : "DE"}
          </button>
          <CardTitle as="h1" className="text-2xl font-display">Quantfolio</CardTitle>
          {initialized === false && (
            <CardDescription>{tx("Create your account to get started.")}</CardDescription>
          )}
        </CardHeader>

        <CardContent className="space-y-6">
          {initialized === false ? (
            /* ── First-run registration ── */
            <Form {...registerForm}>
              <form
                onSubmit={registerForm.handleSubmit((d) => register.mutate(d))}
                className="space-y-4"
              >
                <FormField
                  control={registerForm.control}
                  name="username"
                  render={({ field }) => (
                    <FormItem>
                      <FormLabel>{tx("Username")}</FormLabel>
                      <FormControl>
                        <Input placeholder={tx("Choose a username")} autoFocus autoComplete="username" {...field} />
                      </FormControl>
                      <FormMessage />
                    </FormItem>
                  )}
                />
                <FormField
                  control={registerForm.control}
                  name="password"
                  render={({ field }) => (
                    <FormItem>
                      <FormLabel>{tx("Password")}</FormLabel>
                      <FormControl>
                        <Input type="password" placeholder={tx("At least 8 characters")} autoComplete="new-password" {...field} />
                      </FormControl>
                      <FormMessage />
                    </FormItem>
                  )}
                />
                <FormField
                  control={registerForm.control}
                  name="confirm"
                  render={({ field }) => (
                    <FormItem>
                      <FormLabel>{tx("Confirm password")}</FormLabel>
                      <FormControl>
                        <Input type="password" placeholder={tx("Repeat password")} autoComplete="new-password" {...field} />
                      </FormControl>
                      <FormMessage />
                    </FormItem>
                  )}
                />
                <FormField
                  control={registerForm.control}
                  name="setup_token"
                  render={({ field }) => (
                    <FormItem>
                      <FormLabel>{tx("Setup token")}</FormLabel>
                      <FormControl>
                        <Input type="password" placeholder={tx("From the API log or the server's data folder")} autoComplete="off" {...field} />
                      </FormControl>
                      <p className="text-xs text-text-muted">
                        {tx("Only whoever runs the server can create the first account. Look for “FIRST-RUN SETUP” in")}
                        <code> journalctl -u quantfolio-api</code>{tx(", or read")}{" "}<code>setup_token</code>{" "}{tx("in the data folder.")}
                      </p>
                      <FormMessage />
                    </FormItem>
                  )}
                />
                <Button type="submit" className="w-full" disabled={register.isPending}>
                  {register.isPending ? tx("Creating account...") : tx("Create account")}
                </Button>
              </form>
            </Form>
          ) : (
            /* ── Normal login ── */
            <>
              <Button
                type="button"
                variant="accent"
                size="lg"
                className="w-full"
                onClick={() => passkeyLogin.mutate()}
                disabled={passkeyLogin.isPending}
              >
                <KeyRound className="h-5 w-5 mr-2" />
                {tx(passkeyLogin.isPending ? "Signing in..." : "Continue with passkey")}
              </Button>

              <Accordion type="single" collapsible defaultValue="password" className="border border-border rounded-md">
                <AccordionItem value="password" className="border-none">
                  <AccordionTrigger className="min-h-11 px-4 py-2 text-sm font-medium text-text-secondary hover:text-text-primary">
                    {tx("Password sign-in")}
                  </AccordionTrigger>
                  <AccordionContent className="px-4 pb-4">
                    <Form {...loginForm}>
                      <form
                        onSubmit={loginForm.handleSubmit((d) => passwordLogin.mutate(d))}
                        className="space-y-4"
                      >
                        <FormField
                          control={loginForm.control}
                          name="username"
                          render={({ field }) => (
                            <FormItem>
                              <FormLabel>{tx("Username")}</FormLabel>
                              <FormControl>
                                <Input placeholder={tx("Enter username")} autoComplete="username webauthn" autoCapitalize="none" autoCorrect="off" spellCheck={false} {...field} />
                              </FormControl>
                              <FormMessage />
                            </FormItem>
                          )}
                        />
                        <FormField
                          control={loginForm.control}
                          name="password"
                          render={({ field }) => (
                            <FormItem>
                              <FormLabel>{tx("Password")}</FormLabel>
                              <FormControl>
                                <Input type="password" placeholder={tx("Enter password")} autoComplete="current-password" {...field} />
                              </FormControl>
                              <FormMessage />
                            </FormItem>
                          )}
                        />
                        <Button type="submit" className="w-full" disabled={passwordLogin.isPending}>
                          {tx(passwordLogin.isPending ? "Signing in..." : "Sign in")}
                        </Button>
                      </form>
                    </Form>
                  </AccordionContent>
                </AccordionItem>
              </Accordion>

              <div className="text-center">
                <Button
                  type="button"
                  variant="link"
                  className="text-sm text-text-secondary"
                  onClick={() => {
                    resetForm.setValue("username", loginForm.getValues("username"));
                    setResetOpen(true);
                  }}
                >
                  {tx("Forgot password?")}
                </Button>
              </div>
              <p className="text-center text-sm text-text-secondary">
                {tx("New here? Open the invite link you were sent to create your account.")}
              </p>
            </>
          )}
        </CardContent>
      </Card>

      {/* ── Password reset dialog ── */}
      <Dialog open={resetOpen} onOpenChange={(open) => {
        if (!open) { setTokenMinted(false); resetForm.reset(); }
        setResetOpen(open);
      }}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{tx("Reset password")}</DialogTitle>
            <p className="text-sm font-medium">{tx("Were you invited? Ask the person who invited you to set a new password for you.")}</p>
            <DialogDescription>
              {tx("Enter your server's")}{" "}<code>PASSWORD_RESET_TOKEN</code>{" "}{tx("to get a single-use reset token, then set a new password.")}
            </DialogDescription>
          </DialogHeader>
          <Form {...resetForm}>
            {!tokenMinted ? (
              <div className="space-y-4">
                <FormField
                  control={resetForm.control}
                  name="username"
                  render={({ field }) => (
                    <FormItem>
                      <FormLabel>{tx("Username")}</FormLabel>
                      <FormControl>
                        <Input placeholder={tx("Your username")} autoComplete="username" {...field} />
                      </FormControl>
                      <FormMessage />
                    </FormItem>
                  )}
                />
                <FormField
                  control={resetForm.control}
                  name="reset_token"
                  render={({ field }) => (
                    <FormItem>
                      <FormLabel>{tx("Owner token")}</FormLabel>
                      <FormControl>
                        <Input type="password" placeholder={tx("Value of PASSWORD_RESET_TOKEN")} autoComplete="one-time-code" {...field} />
                      </FormControl>
                      <FormMessage />
                    </FormItem>
                  )}
                />
                <Button
                  type="button"
                  className="w-full"
                  disabled={passwordResetRequest.isPending}
                  onClick={resetForm.handleSubmit((d) =>
                    passwordResetRequest.mutate({ username: d.username, owner_token: d.reset_token })
                  )}
                >
                  {passwordResetRequest.isPending ? tx("Requesting...") : tx("Request reset token")}
                </Button>
              </div>
            ) : (
              <div className="space-y-4">
                <FormField
                  control={resetForm.control}
                  name="new_password"
                  render={({ field }) => (
                    <FormItem>
                      <FormLabel>{tx("New password")}</FormLabel>
                      <FormControl>
                        <Input type="password" placeholder={tx("At least 8 characters")} autoComplete="new-password" {...field} />
                      </FormControl>
                      <FormMessage />
                    </FormItem>
                  )}
                />
                <Button
                  type="button"
                  className="w-full"
                  disabled={passwordReset.isPending}
                  onClick={resetForm.handleSubmit((d) => passwordReset.mutate(d))}
                >
                  {passwordReset.isPending ? tx("Resetting...") : tx("Set new password")}
                </Button>
              </div>
            )}
          </Form>
        </DialogContent>
      </Dialog>
    </main>
  );
}
