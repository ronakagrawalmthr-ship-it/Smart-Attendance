'use client';

import React from 'react';
import AppleDeluxeShell from '@/components/AppleDeluxeShell';
import RecoveryBinView from '@/components/RecoveryBinView';

export default function AdminRecoveryPage() {
  return (
    <AppleDeluxeShell userRole="College Administrator">
      <RecoveryBinView />
    </AppleDeluxeShell>
  );
}
