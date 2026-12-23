import React from 'react';

interface DashboardCardProps {
  title: string;
  value: string | number;
  description?: string;
  icon?: React.ReactNode;
}

const DashboardCard: React.FC<DashboardCardProps> = ({ title, value, description, icon }) => {
  return (
    <div className="bg-gray-800 rounded-lg p-6 shadow-lg hover:shadow-xl transition-shadow duration-300">
      <div className="flex items-center mb-4">
        {icon && <div className="mr-4 text-green-400">{icon}</div>}
        <h3 className="text-xl font-semibold text-white">{title}</h3>
      </div>
      <div className="mb-2">
        <p className="text-3xl font-bold text-green-400">{value}</p>
      </div>
      {description && (
        <p className="text-gray-400 text-sm mt-2">{description}</p>
      )}
    </div>
  );
};

export default DashboardCard;