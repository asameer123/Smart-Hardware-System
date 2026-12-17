/**
 * Smart Hardware — Payment initiation helper (shared by checkout + confirmation).
 * Server decides the provider and returns redirect_url / fields / instructions.
 */

import api from './api.js';
import { confirmDialog, safeUrl } from './utils.js';

/** Submit a provider form (eSewa requires POST form fields). */
export function submitPaymentForm(action, fields, method = 'POST') {
    const url = safeUrl(action);
    if (!url) throw new Error('Invalid payment redirect URL.');
    const form = document.createElement('form');
    form.method = String(method || 'POST').toUpperCase() === 'GET' ? 'GET' : 'POST';
    form.action = url;
    form.style.display = 'none';
    Object.entries(fields || {}).forEach(([key, value]) => {
        const input = document.createElement('input');
        input.type = 'hidden';
        input.name = key;
        input.value = String(value ?? '');
        form.appendChild(input);
    });
    document.body.appendChild(form);
    form.submit();
}

/**
 * Initiate payment for an order and follow the provider.
 * Returns `{ type: 'redirecting' | 'instructions' | 'pending' | 'done', result }`.
 */
export async function startPayment(orderId) {
    const result = await api.initiatePayment(orderId);
    const provider = result.provider || result.method;
    if (provider === 'bank' || result.instructions) {
        return { type: 'instructions', result };
    }
    if (result.fields && result.redirect_url) {
        submitPaymentForm(result.redirect_url, result.fields, result.http_method);
        return { type: 'redirecting', result };
    }
    if (result.redirect_url) {
        const url = safeUrl(result.redirect_url);
        if (!url) throw new Error('Invalid payment redirect URL.');
        window.location.href = url;
        return { type: 'redirecting', result };
    }
    return { type: 'done', result };
}

/** Test-mode helper: drive the signed test webhook server-side. */
export async function simulateTestPayment(orderId, state = 'success') {
    return api.simulateTestPayment(orderId, state);
}

export { confirmDialog };
