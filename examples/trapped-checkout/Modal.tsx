import React from 'react';

export function CheckoutModal({ isOpen, onConfirm, onClose }: {
  isOpen: boolean;
  onConfirm: () => void;
  onClose: () => void;
}) {
  if (!isOpen) return null;

  return (
    <div className="modal-overlay" role="dialog" aria-modal="true" aria-label="Order Confirmation">
      <div className="modal-card">
        <h2>Confirm Purchase</h2>
        <input id="promo-code" type="text" placeholder="Promo code" />
        <div className="btn-primary" onClick={onConfirm}>
          Pay Now
        </div>
        <div className="btn-secondary" onClick={onClose}>
          Cancel
        </div>
      </div>
    </div>
  );
}
