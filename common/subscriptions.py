"""One subscription (queue) per consuming service, filtered by event_type (section 4.2)."""
SUBSCRIPTIONS = {
    "notification": ["AppointmentBooked", "AppointmentRescheduled", "AppointmentCancelled", "PatientCheckedIn",
                     "CriticalLabValueDetected", "MedicationDispensed", "PatientDischarged", "InvoiceGenerated",
                     "PaymentReceived", "StockBelowReorderLevel", "PatientRegistered"],
    "emr": ["PatientCheckedIn", "LabResultReady", "MedicationDispensed", "PatientAdmitted", "PatientDischarged"],
    "lab": ["LabOrdered"],
    "pharmacy": ["PrescriptionIssued"],
    "billing": ["AppointmentBooked", "EncounterClosed", "LabResultReady", "MedicationDispensed", "PatientAdmitted",
                "PatientDischarged"],
    "agents": ["CriticalLabValueDetected", "LabResultReady", "PrescriptionIssued", "StockBelowReorderLevel",
               "PatientCheckedIn", "EncounterClosed", "PatientAdmitted", "PatientDischarged", "InvoiceGenerated"],
    "doctor": ["PatientCheckedIn"],
}
