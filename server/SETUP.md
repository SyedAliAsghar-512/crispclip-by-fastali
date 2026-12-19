# Selling CrispClip: setup (free, about 10 minutes)

Orders land in a Google Sheet, you get an email for each one, and you approve them in
**CrispClip Key Maker**, which makes the key and emails it to the buyer. No fees, no server.

## 1. Order sheet (Google, free)

1. Go to <https://sheets.new> and name the sheet **CrispClip Orders**.
2. **Extensions → Apps Script**. Delete what's there, paste everything from `server/Code.gs`, and click **Save**.
3. At the top, pick the **setup** function and click **Run**. Allow the permissions Google asks for
   (the script needs your sheet, Gmail to send keys, and Drive for payment screenshots).
4. Click **Deploy → New deployment → Web app**:
   - Execute as: **Me**
   - Who has access: **Anyone**
   - Click **Deploy** and copy the **Web app URL**.
5. Back in the sheet, open the **Settings** tab and copy the **Admin token**.

## 2. App settings (`crispclip/store_config.json`)

Replace the `PASTE_` lines:

| Line | What to paste |
|---|---|
| `"iban"` | Your IBAN (shown to buyers on the payment screen) |
| `"orders_url"` | The Web app URL from step 1.4 |
| `"support_email"` | The email buyers can write to if they prefer email |

Bank name and account title are already set to **NayaPay** and **Syed Ali Asghar**.
Prices: Monthly Rs 1,000 and Lifetime Rs 10,000; edit `"price"` to change them (also update `PRICES` in `Code.gs`).

## 3. Key Maker (your computer only)

```bash
python -m keymaker
```

Open **Settings** and paste the Web app URL and the Admin token. Then click **Back Up Signing Key** and save the
file somewhere safe (a USB drive). Without it you can't make keys that CrispClip accepts.

Never share the signing key or the admin token, and never put them in the GitHub repo.

## Daily use

1. You get an email: **New CrispClip order CC-XXXXXX**.
2. Check the payment in your NayaPay or bank app.
3. Open Key Maker → **Orders** → select the order → **Approve and Send Key**.
   The buyer gets the key by email, and CrispClip activates itself the next time it opens online.
4. Payment missing? **Reject**, with a short note. The buyer gets an email.

Orders that came by email or WhatsApp: use **Make Key**, paste the buyer's Machine ID, pick the plan, and send the key yourself.

To cancel a key (refund or abuse): **Issued Keys → Cancel Key**, then publish the website so
`docs/revoked.json` goes live. Apps check it once a day when online.

## Updating the script

When CrispClip needs a newer order-sheet script (for example 1.1.4 adds free-export counting and license moves):

1. Open the sheet > **Extensions > Apps Script**.
2. Select all the code in `Code.gs`, paste the new `server/Code.gs`, and click **Save**.
3. **Deploy > Manage deployments** > the pencil (Edit) on your web app > **Version: New version** > **Deploy**.

The web app URL stays the same, so the app and Key Maker keep working. A "Trials" tab appears by itself the
first time a free export is counted.
