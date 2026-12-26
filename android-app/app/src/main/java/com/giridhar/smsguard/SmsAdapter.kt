package com.giridhar.smsguard

import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.TextView
import androidx.core.content.ContextCompat
import androidx.recyclerview.widget.DiffUtil
import androidx.recyclerview.widget.RecyclerView
import java.text.NumberFormat
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

class SmsAdapter(
    private var items: List<SmsRecord>,
    private var maskSensitive: Boolean,
    private val onItemClick: (SmsRecord) -> Unit
) : RecyclerView.Adapter<SmsAdapter.ViewHolder>() {

    private val dateFmt = SimpleDateFormat("dd MMM, hh:mm a", Locale.getDefault())
    private val inrFmt = NumberFormat.getNumberInstance(Locale("en", "IN")).apply {
        maximumFractionDigits = 2
        minimumFractionDigits = 0
    }

    class ViewHolder(view: View) : RecyclerView.ViewHolder(view) {
        val viewAccent: View = view.findViewById(R.id.viewAccent)
        val tvSender: TextView = view.findViewById(R.id.tvSender)
        val tvBadge: TextView = view.findViewById(R.id.tvBadge)
        val tvBody: TextView = view.findViewById(R.id.tvBody)
        val tvReason: TextView = view.findViewById(R.id.tvReason)
        val tvMeta: TextView = view.findViewById(R.id.tvMeta)
    }

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): ViewHolder {
        val view = LayoutInflater.from(parent.context).inflate(R.layout.item_sms, parent, false)
        return ViewHolder(view)
    }

    override fun onBindViewHolder(holder: ViewHolder, position: Int) {
        val item = items[position]
        val ctx = holder.itemView.context

        holder.tvSender.text = item.sender
        holder.tvBody.text = if (maskSensitive) item.maskedBody else item.body
        holder.tvMeta.text = dateFmt.format(Date(item.timestamp))
        holder.tvReason.text = item.reason

        when (item.category) {
            SmsCategory.TRANSACTION -> {
                val isCredit = item.txType == TxType.CREDIT
                val sign = if (isCredit) "+" else "-"
                holder.tvBadge.text = "$sign₹${inrFmt.format(item.amount)}"
                holder.tvBadge.setTextColor(
                    ContextCompat.getColor(ctx, if (isCredit) R.color.credit_text else R.color.debit_text)
                )
                holder.tvBadge.setBackgroundResource(
                    if (isCredit) R.drawable.bg_badge_credit else R.drawable.bg_badge_debit
                )
                holder.viewAccent.setBackgroundColor(
                    ContextCompat.getColor(ctx, if (isCredit) R.color.credit_accent else R.color.debit_accent)
                )
                holder.tvReason.setTextColor(
                    ContextCompat.getColor(ctx, if (isCredit) R.color.credit_text else R.color.debit_text)
                )
            }
            SmsCategory.SPAM -> {
                holder.tvBadge.text = "SPAM"
                holder.tvBadge.setTextColor(ContextCompat.getColor(ctx, R.color.spam_text))
                holder.tvBadge.setBackgroundResource(R.drawable.bg_badge_spam)
                holder.viewAccent.setBackgroundColor(ContextCompat.getColor(ctx, R.color.spam_accent))
                holder.tvReason.setTextColor(ContextCompat.getColor(ctx, R.color.spam_text))
            }
            SmsCategory.GENERAL -> {
                holder.tvBadge.text = "SAFE"
                holder.tvBadge.setTextColor(ContextCompat.getColor(ctx, R.color.general_text))
                holder.tvBadge.setBackgroundResource(R.drawable.bg_badge_general)
                holder.viewAccent.setBackgroundColor(ContextCompat.getColor(ctx, R.color.general_accent))
                holder.tvReason.setTextColor(ContextCompat.getColor(ctx, R.color.text_muted))
            }
        }

        holder.itemView.setOnClickListener { onItemClick(item) }
    }

    override fun getItemCount(): Int = items.size

    fun updateData(newItems: List<SmsRecord>, mask: Boolean) {
        if (mask != maskSensitive) {
            items = newItems
            maskSensitive = mask
            notifyDataSetChanged()
            return
        }
        val oldItems = items
        val diff = DiffUtil.calculateDiff(object : DiffUtil.Callback() {
            override fun getOldListSize(): Int = oldItems.size
            override fun getNewListSize(): Int = newItems.size
            override fun areItemsTheSame(oldPos: Int, newPos: Int): Boolean {
                val o = oldItems[oldPos]
                val n = newItems[newPos]
                return o.timestamp == n.timestamp && o.sender == n.sender
            }
            override fun areContentsTheSame(oldPos: Int, newPos: Int): Boolean =
                oldItems[oldPos] == newItems[newPos]
        })
        items = newItems
        diff.dispatchUpdatesTo(this)
    }
}
