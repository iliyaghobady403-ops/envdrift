import express from "express";
import Stripe from "stripe";

const { SENDGRID_API_KEY, REDIS_URL } = process.env;
const stripe = new Stripe(process.env.STRIPE_SECRET_KEY);
const webhookSecret = process.env.STRIPE_WEBHOOK_SECRET;
const port = process.env.PORT || 3000;
const newCheckout = process.env.FEATURE_NEW_CHECKOUT === "true";

export const supabaseAdmin = createClient(process.env.APP_URL, process.env.NEXT_PUBLIC_SUPABASE_SERVICE_ROLE_KEY);
connect(process.env.DATABASE_URL, REDIS_URL, SENDGRID_API_KEY, webhookSecret, newCheckout);
express().listen(port);
