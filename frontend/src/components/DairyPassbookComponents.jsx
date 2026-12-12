import React from 'react'
import { History, ShieldCheck, UserCheck, Landmark, BadgeCheck, Users } from 'lucide-react'

/**
 * Beneficiary & Milk Union Member Card displayed at the top of the farmer's
 * Milk Collection Passbook & History.
 */
export function BeneficiaryMemberCard({ member }) {
  const name = member?.name || 'Ramesh Gowda'
  const memberId = member?.farmer_id || 'DCS-101'
  const bankName = member?.bank_name || 'Karnataka Gramin Bank'
  const last3 = member?.bank_account_last3 || '482'

  return (
    <div className="bg-white border border-emerald-200 rounded-2xl p-4 shadow-xs">
      <div className="flex items-center justify-between gap-2 mb-3">
        <div className="flex items-center gap-2">
          <div className="w-8 h-8 rounded-xl bg-emerald-100 text-emerald-700 flex items-center justify-center shrink-0">
            <UserCheck className="w-4 h-4" />
          </div>
          <div>
            <h3 className="text-xs font-bold uppercase tracking-wider text-emerald-900">
              Beneficiary &amp; Milk Union Member
            </h3>
            <p className="text-[11px] text-gray-500">
              Verified DBT &amp; cooperative payout account
            </p>
          </div>
        </div>
        <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-[11px] font-bold bg-emerald-50 text-emerald-800 border border-emerald-200">
          <BadgeCheck className="w-3.5 h-3.5 text-emerald-600" />
          Active Member
        </span>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <div className="bg-gray-50 border border-gray-200 rounded-xl px-3 py-2.5">
          <div className="text-[10px] font-bold uppercase tracking-wider text-gray-500">
            Beneficiary Name
          </div>
          <div className="text-sm font-bold text-gray-900 mt-0.5">{name}</div>
        </div>

        <div className="bg-amber-50/70 border border-amber-200 rounded-xl px-3 py-2.5">
          <div className="text-[10px] font-bold uppercase tracking-wider text-amber-800">
            Milk Union Member ID
          </div>
          <div className="text-sm font-bold font-mono text-amber-900 mt-0.5">{memberId}</div>
        </div>

        <div className="bg-sky-50/70 border border-sky-200 rounded-xl px-3 py-2.5">
          <div className="text-[10px] font-bold uppercase tracking-wider text-sky-800 flex items-center gap-1">
            <Landmark className="w-3 h-3 text-sky-700" />
            Connected Bank Account
          </div>
          <div className="text-sm font-bold font-mono text-sky-950 mt-0.5">
            XXXXXX{last3}
          </div>
          <div className="text-[11px] text-sky-800 font-medium">{bankName}</div>
        </div>
      </div>
    </div>
  )
}

/**
 * Operator-only recent dairy SMS alerts preview banner used inside
 * MilkCollectionCenterPortal (never rendered in Farmer View).
 */
export function SmsAlertsBanner({
  smsLogs = [],
  maxItems = 5,
  emptyMessage = 'No dairy SMS alerts sent yet.',
}) {
  return (
    <div className="bg-amber-50 border border-amber-200 rounded-2xl p-4">
      <div className="flex items-center justify-between mb-2">
        <h3 className="text-xs font-bold uppercase tracking-wider text-amber-900">
          SMS Dispatch Outbox Log (Operator View · Single-Line GSM-7)
        </h3>
        <span className="text-[11px] text-amber-700 font-semibold">
          {smsLogs.length} sent
        </span>
      </div>
      {smsLogs.length === 0 ? (
        <p className="text-xs text-amber-800/80">{emptyMessage}</p>
      ) : (
        <div className="space-y-1.5">
          {smsLogs.slice(0, maxItems).map((sms) => (
            <div
              key={sms.id}
              className="bg-white border border-amber-100 rounded-lg px-3 py-2 text-xs font-mono text-gray-800 flex flex-col sm:flex-row sm:items-center justify-between gap-2"
            >
              <span className="break-all">{sms.message_text}</span>
              <span
                className={`text-[10px] font-sans font-semibold px-2 py-0.5 rounded shrink-0 ${
                  sms.status?.startsWith('failed:')
                    ? 'bg-red-100 text-red-800'
                    : 'bg-amber-100 text-amber-800'
                }`}
              >
                {sms.recipient_phone} · {sms.char_count}/160 · {sms.status || sms.provider}
              </span>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

/**
 * Shared immutable Milk Collection Passbook table (Milk Pour History).
 * Every confirmed pour displays the Member ID and a green "IoT Verified • Locked" badge
 * with truncated SHA-256 seal. Post-pour editing is permanently disabled.
 */
export function PassbookTable({
  logs = [],
  loading = false,
  fallbackMemberId = 'DCS-101',
  expandedAuditId = null,
  onToggleAudit,
  showMemberName = false,
  showFinanceSync = true,
  distinctMembersCount = null,
  memberNamesById = {},
}) {
  const columnCount = 8 + (showMemberName ? 1 : 0) + (showFinanceSync ? 1 : 0)

  return (
    <div className="bg-white border border-gray-200 rounded-2xl overflow-hidden">
      <div className="px-4 py-3 bg-gray-50/70 border-b border-gray-200 flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2.5">
          <h3 className="text-xs sm:text-sm font-bold text-gray-800">
            Milk Pour History
          </h3>
          {distinctMembersCount !== null && (
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-bold bg-indigo-100 text-indigo-900 border border-indigo-200">
              <Users className="w-3.5 h-3.5 text-indigo-700" />
              Total Members Poured: {distinctMembersCount}
            </span>
          )}
        </div>
        <span className="text-[11px] text-gray-500 font-medium">
          {logs.length} verified record{logs.length === 1 ? '' : 's'}
        </span>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[680px] text-left text-xs sm:text-sm">
          <thead className="bg-gray-50 text-gray-600 font-semibold border-b border-gray-200 whitespace-nowrap">
            <tr>
              <th className="py-2.5 px-3">Date</th>
              <th className="py-2.5 px-3">Member ID</th>
              {showMemberName && <th className="py-2.5 px-3">Member Name</th>}
              <th className="py-2.5 px-3">Shift</th>
              <th className="py-2.5 px-3 text-right">Litres</th>
              <th className="py-2.5 px-3 text-right">Fat %</th>
              <th className="py-2.5 px-3 text-right">SNF %</th>
              <th className="py-2.5 px-3 text-right">Amount</th>
              <th className="py-2.5 px-3 text-center">IoT Integrity</th>
              {showFinanceSync && <th className="py-2.5 px-3 text-center">Finance Sync</th>}
            </tr>
          </thead>
          <tbody className="divide-y divide-gray-100">
            {loading ? (
              <tr>
                <td colSpan={columnCount} className="py-6 text-center text-gray-400">
                  Loading passbook...
                </td>
              </tr>
            ) : logs.length === 0 ? (
              <tr>
                <td colSpan={columnCount} className="py-6 text-center text-gray-400">
                  No milk pours recorded yet.
                </td>
              </tr>
            ) : (
              logs.map((row) => {
                const shortSeal = row.integrity_hash ? row.integrity_hash.slice(0, 8) : ''
                const memberIdDisplay =
                  row.farmer_id && row.farmer_id.trim() && row.farmer_id.trim() !== '-'
                    ? row.farmer_id
                    : fallbackMemberId
                const memberNameDisplay =
                  row.member_name ||
                  memberNamesById[memberIdDisplay.trim().toUpperCase()] ||
                  '—'
                return (
                  <React.Fragment key={row.id}>
                    <tr className="hover:bg-gray-50">
                      <td className="py-2.5 px-3 font-medium text-gray-900">
                        <div>{row.collection_date}</div>
                        {row.is_corrected && (
                          <button
                            type="button"
                            title={row.last_correction_reason || 'Legacy correction audit — click to view'}
                            onClick={() => onToggleAudit?.(row.id)}
                            className="mt-0.5 inline-flex items-center gap-1 px-1.5 py-0.5 rounded-full text-[10px] font-bold bg-indigo-100 text-indigo-800 border border-indigo-200 hover:bg-indigo-200"
                          >
                            <History className="w-2.5 h-2.5" />
                            Corrected ({row.audits?.length || 1})
                          </button>
                        )}
                      </td>
                      <td className="py-2.5 px-3 text-xs font-bold font-mono text-amber-800 whitespace-nowrap">
                        {memberIdDisplay}
                      </td>
                      {showMemberName && (
                        <td className="py-2.5 px-3 font-medium text-gray-900 whitespace-nowrap">
                          {memberNameDisplay}
                        </td>
                      )}
                      <td className="py-2.5 px-3">
                        <span className="px-2 py-0.5 rounded text-[11px] font-bold bg-amber-100 text-amber-800">
                          {row.shift}
                        </span>
                      </td>
                      <td className="py-2.5 px-3 text-right whitespace-nowrap">{row.litres} L</td>
                      <td className="py-2.5 px-3 text-right whitespace-nowrap">{row.fat_pct}%</td>
                      <td className="py-2.5 px-3 text-right whitespace-nowrap">{row.snf_pct}%</td>
                      <td className="py-2.5 px-3 text-right font-bold text-gray-900 whitespace-nowrap">
                        Rs.{Number(row.total_amount).toLocaleString()}
                      </td>
                      <td className="py-2.5 px-3 text-center">
                        <span
                          title={`Device: ${row.source_device || 'AMCS-IOT-SCALE'} · SHA-256: ${row.integrity_hash || 'locked'}`}
                          className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold bg-emerald-100 text-emerald-800 border border-emerald-200 whitespace-nowrap"
                        >
                          <ShieldCheck className="w-3 h-3 text-emerald-700 shrink-0" />
                          <span>IoT Verified • Locked</span>
                          {shortSeal && (
                            <span className="font-mono text-[9px] text-emerald-700">
                              #{shortSeal}
                            </span>
                          )}
                        </span>
                      </td>
                      {showFinanceSync && (
                        <td className="py-2.5 px-3 text-center">
                          {row.settled_to_finance ? (
                            <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-emerald-100 text-emerald-800">
                              Synced
                            </span>
                          ) : (
                            <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-gray-100 text-gray-600">
                              Pending Month-End
                            </span>
                          )}
                        </td>
                      )}
                    </tr>
                    {row.is_corrected && expandedAuditId === row.id && (
                      <tr className="bg-indigo-50/50">
                        <td colSpan={columnCount} className="px-4 py-3 text-xs">
                          <div className="font-bold text-indigo-900 mb-1.5">
                            Before vs After Correction Audit Trail
                          </div>
                          {(row.audits || []).length === 0 ? (
                            <p className="text-gray-600">Reason: {row.last_correction_reason}</p>
                          ) : (
                            <div className="space-y-1.5">
                              {row.audits.map((a) => (
                                <div
                                  key={a.id}
                                  className="bg-white border border-indigo-100 rounded-lg p-2 flex flex-wrap items-center justify-between gap-2"
                                >
                                  <div className="space-x-3 font-mono text-[11px] text-gray-800">
                                    <span>
                                      Litres: {a.old_litres}L -&gt; <strong>{a.new_litres}L</strong>
                                    </span>
                                    <span>
                                      Fat: {a.old_fat}% -&gt; <strong>{a.new_fat}%</strong>
                                    </span>
                                    <span>
                                      SNF: {a.old_snf}% -&gt; <strong>{a.new_snf}%</strong>
                                    </span>
                                    <span>
                                      Amt: Rs.{a.old_amount} -&gt; <strong>Rs.{a.new_amount}</strong>
                                    </span>
                                  </div>
                                  <div className="text-[11px] text-indigo-900">
                                    <strong>Reason:</strong> {a.reason} ·{' '}
                                    <span className="text-gray-500">by {a.edited_by}</span>
                                  </div>
                                </div>
                              ))}
                            </div>
                          )}
                        </td>
                      </tr>
                    )}
                  </React.Fragment>
                )
              })
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}
