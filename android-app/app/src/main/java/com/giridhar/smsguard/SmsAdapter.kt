package com.giridhar.smsguard

import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.TextView
import androidx.recyclerview.widget.RecyclerView
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

class SmsAdapter(
    private var items: List<SmsRecord>,
    private var maskSensitive: Boolean
) : RecyclerView.Adapter<SmsAdapter.ViewHolder>() {

    private val dateFmt = SimpleDateFormat("dd MMM, hh:mm a", Locale.getDefault())

    class ViewHolder(view: View) : RecyclerView.ViewHolder(view) {
        val tvSender: TextView = view.findViewById(R.id.tvSender)
        val tvBadge: TextView = view.findViewById(R.id.tvBadge)
        val tvBody: TextView = view.findViewById(R.id.tvBody)
        val tvMeta: TextView = view.findViewById(R.id.tvMeta)
    }

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): ViewHolder {
        val view = LayoutInflater.from(parent.context).inflate(R.layout.item_sms, parent, false)
        return ViewHolder(view)
    }

    override fun onBindViewHolder(holder: ViewHolder, position: Int) {
        val item = items[position]
        holder.tvSender.text = item.sender
        holder.tvBody.text = if (maskSensitive) item.maskedBody else item.body
        holder.tvMeta.text = dateFmt.format(Date(item.timestamp))

        holder.tvBadge.text = when (item.category) {
            SmsCategory.TRANSACTION -> "${item.txType} ₹${"%.2f".format(item.amount)}"
            SmsCategory.SPAM -> "SPAM (${item.reason})"
            SmsCategory.GENERAL -> "GENERAL"
        }
    }

    override fun getItemCount(): Int = items.size

    fun updateData(newItems: List<SmsRecord>, mask: Boolean) {
        items = newItems
        maskSensitive = mask
        notifyDataSetChanged()
    }
}
